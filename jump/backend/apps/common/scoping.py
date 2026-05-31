"""MoH hospital-scoping helper.

Hospital staff are always confined to their own hospital by each view's
``get_queryset``. The Ministry of Health, by contrast, sees national data.
This helper lets MoH users *optionally* narrow any list to a single hospital
via a ``?hospital=<id>`` query parameter, so the oversight dashboards can drill
into one facility without changing the default (national) view.

Usage inside a ``get_queryset``::

    qs = apply_moh_hospital_scope(qs, self.request, "registering_hospital")

The filter is applied only for MoH users and only when a numeric ``hospital``
query parameter is present; for every other case the queryset is returned
unchanged.
"""
from __future__ import annotations


def get_scope_hospital_id(request):
    """Return the requested hospital id (int) for an MoH scope, or None.

    Returns None when the user is not MoH, when no ``hospital`` param is
    present, or when the value is not a valid integer.
    """
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated or getattr(user, "role", None) != "MOH":
        return None
    raw = request.query_params.get("hospital")
    if not raw:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def apply_moh_hospital_scope(qs, request, field="hospital"):
    """Filter ``qs`` to a single hospital when an MoH user requests it.

    ``field`` is the queryset lookup path to the hospital FK (e.g.
    ``"hospital"``, ``"registering_hospital"``, ``"actor_user__hospital"``).
    """
    hospital_id = get_scope_hospital_id(request)
    if hospital_id is None:
        return qs
    return qs.filter(**{f"{field}_id": hospital_id})
