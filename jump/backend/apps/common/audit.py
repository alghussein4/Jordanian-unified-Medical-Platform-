import logging

from .metrics import audit_record_failures_total
from .models import AuditEntry

logger = logging.getLogger(__name__)


def record(request, action: str, entity_type: str, entity_id, *, before=None, after=None):
    """Persist an AuditEntry. Best-effort, swallows errors.

    IMPORTANT: callers must invoke ``record()`` inside the same
    ``transaction.atomic`` block as the write it audits. Without that, a
    racing request can overwrite the row between the audited save and the
    audit insert, so the audit row's ``before``/``after`` snapshot drifts
    away from what was actually stored. Wrapping save+audit in one atomic
    block makes the pair commit together (or roll back together).
    """
    try:
        ip = ""
        if request is not None:
            ip = request.META.get("HTTP_X_FORWARDED_FOR", "") or request.META.get("REMOTE_ADDR", "")
        AuditEntry.objects.create(
            actor_user=getattr(request, "user", None) if request and getattr(request, "user", None) and request.user.is_authenticated else None,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            before=before or {},
            after=after or {},
            ip=ip[:64],
        )
    except Exception:
        try:
            audit_record_failures_total.inc(
                labels={"action": action, "entity_type": entity_type},
            )
        except Exception:
            # Never let metrics bookkeeping mask the original failure.
            logger.exception("Failed to increment audit_record_failures_total")
        logger.exception(
            "Failed to record audit entry",
            extra={
                "audit_action": action,
                "audit_entity_type": entity_type,
                "audit_entity_id": str(entity_id),
            },
        )
