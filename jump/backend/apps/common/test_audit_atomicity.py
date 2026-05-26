"""Static check: every audit ``record()`` call must run inside the
same ``transaction.atomic`` block as the write it audits.

The contract lives in ``apps.common.audit.record``'s docstring: if
the audited save commits and the audit insert does not (or vice
versa, or another writer races in between), the audit row's
``before``/``after`` snapshot drifts from what was actually stored
and the trail silently lies. Today that contract is enforced only
by code review.

This test walks every ``apps/**/*.py`` file with ``ast`` and flags
any call to ``record(...)`` / ``audit.record(...)`` / the common
``audit_record`` alias that is not lexically inside either:

  * a ``with transaction.atomic(...):`` block (possibly nested
    among other ``with`` items), or
  * a function/method decorated with ``@transaction.atomic`` /
    ``@transaction.atomic(...)``.

Intentional exceptions (read-only audit emitters, drill commands,
the audit module itself and these tests) live in
``ALLOWED_NON_ATOMIC_CALLS`` with a comment explaining why.
"""

import ast
import pathlib

from django.test import SimpleTestCase


APPS_ROOT = pathlib.Path(__file__).resolve().parent.parent


AUDIT_CALL_NAMES = frozenset({"record", "audit_record"})


# (relative posix path under apps/, qualified-name-of-enclosing-callable-or-"<module>")
# Each entry is an explicit, reviewed exception to the
# "wrap save+audit in one transaction.atomic" rule. Keep the list
# short; prefer fixing the call site over adding an entry.
ALLOWED_NON_ATOMIC_CALLS = {
    # Read-only ranking endpoint. Emits a single audit row recording
    # "MoH requested this allocation ranking"; there is no model
    # write to pair the audit with, so no atomic boundary applies.
    ("coordination/views.py", "kidney_allocation_for_donor"),
    ("coordination/views.py", "liver_allocation_for_donor"),
    # Ops drill: deliberately triggers audit.record() failures in a
    # loop to exercise the audit_record_failures_total alert path.
    # No model save is being audited.
    ("common/management/commands/force_audit_failure.py", "Command.handle"),
}


def _is_audit_call(node: ast.Call) -> bool:
    """True if ``node`` looks like an audit ``record()`` invocation."""
    func = node.func
    if isinstance(func, ast.Name) and func.id in AUDIT_CALL_NAMES:
        return True
    if isinstance(func, ast.Attribute) and func.attr == "record":
        # ``audit.record(...)`` (matches the module alias used by the
        # drill command and other callers that import the module).
        value = func.value
        if isinstance(value, ast.Name) and value.id == "audit":
            return True
    return False


def _is_atomic_decorator(dec: ast.expr) -> bool:
    """``@transaction.atomic`` or ``@transaction.atomic(...)``."""
    target = dec.func if isinstance(dec, ast.Call) else dec
    if isinstance(target, ast.Attribute) and target.attr == "atomic":
        value = target.value
        if isinstance(value, ast.Name) and value.id == "transaction":
            return True
    if isinstance(target, ast.Name) and target.id == "atomic":
        # bare ``from django.db.transaction import atomic`` style
        return True
    return False


def _with_item_is_atomic(item: ast.withitem) -> bool:
    expr = item.context_expr
    target = expr.func if isinstance(expr, ast.Call) else expr
    if isinstance(target, ast.Attribute) and target.attr == "atomic":
        value = target.value
        if isinstance(value, ast.Name) and value.id == "transaction":
            return True
    if isinstance(target, ast.Name) and target.id == "atomic":
        return True
    return False


def _enclosing_qualname(stack):
    """Build a dotted qualname from the FunctionDef/ClassDef ancestor
    chain (outermost-first). Returns ``"<module>"`` for top-level calls.
    """
    parts = [
        n.name for n in stack
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    return ".".join(parts) if parts else "<module>"


def _find_violations(tree: ast.AST):
    """Yield (lineno, qualname) for each audit call not inside an atomic block."""
    violations = []

    def visit(node, stack):
        if isinstance(node, ast.Call) and _is_audit_call(node):
            in_atomic = False
            for ancestor in stack:
                if isinstance(ancestor, ast.With) and any(
                    _with_item_is_atomic(it) for it in ancestor.items
                ):
                    in_atomic = True
                    break
                if isinstance(ancestor, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                    _is_atomic_decorator(d) for d in ancestor.decorator_list
                ):
                    in_atomic = True
                    break
            if not in_atomic:
                violations.append((node.lineno, _enclosing_qualname(stack)))

        stack.append(node)
        for child in ast.iter_child_nodes(node):
            visit(child, stack)
        stack.pop()

    visit(tree, [])
    return violations


class AuditRecordInsideAtomicTest(SimpleTestCase):
    """Audit calls must be paired with their write in one transaction."""

    def test_every_audit_record_call_is_inside_transaction_atomic(self):
        scanned_files = 0
        scanned_call_sites = 0
        unexpected = []  # real violations
        stale_allow = set(ALLOWED_NON_ATOMIC_CALLS)  # entries we never hit

        for path in sorted(APPS_ROOT.rglob("*.py")):
            # Skip the audit module itself (defines record()) and this
            # test file (references the symbols by name in strings).
            rel = path.relative_to(APPS_ROOT).as_posix()
            if rel in {"common/audit.py", "common/test_audit_atomicity.py"}:
                continue
            # Skip the unit tests for audit.record() — they invoke
            # record() directly to assert best-effort failure
            # behaviour; there's no model save to pair with.
            if rel == "common/tests.py":
                continue

            try:
                source = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            try:
                tree = ast.parse(source, filename=str(path))
            except SyntaxError:
                continue

            scanned_files += 1
            for lineno, qualname in _find_violations(tree):
                scanned_call_sites += 1
                key = (rel, qualname)
                if key in ALLOWED_NON_ATOMIC_CALLS:
                    stale_allow.discard(key)
                    continue
                unexpected.append(f"{rel}:{lineno} in {qualname}")

        self.assertGreater(
            scanned_files, 0,
            "AST scanner found no Python files under apps/ — the test is "
            "looking in the wrong directory and would silently pass.",
        )

        self.assertFalse(
            unexpected,
            "Audit record() call(s) not wrapped in transaction.atomic. "
            "Either wrap the save+audit pair in `with transaction.atomic():` "
            "(or decorate the view with `@transaction.atomic`), or — if "
            "this call really has no paired write — add it to "
            "ALLOWED_NON_ATOMIC_CALLS in "
            "apps/common/test_audit_atomicity.py with a comment "
            "explaining why.\nOffenders:\n  - " + "\n  - ".join(unexpected),
        )

        self.assertFalse(
            stale_allow,
            "ALLOWED_NON_ATOMIC_CALLS has entries that no longer match "
            "any real call site. Remove them so the allow-list does not "
            "rot:\n  - " + "\n  - ".join(
                f"{p} :: {q}" for p, q in sorted(stale_allow)
            ),
        )
