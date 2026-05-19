from .models import AuditEntry


def record(request, action: str, entity_type: str, entity_id, *, before=None, after=None):
    """Persist an AuditEntry. Best-effort, swallows errors."""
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
        pass
