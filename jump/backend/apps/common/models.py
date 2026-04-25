from django.conf import settings
from django.db import models


class AuditEntry(models.Model):
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_entries",
    )
    action = models.CharField(max_length=64)
    entity_type = models.CharField(max_length=64)
    entity_id = models.CharField(max_length=64)
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)
    ip = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-occurred_at"]

    def __str__(self):
        return f"{self.action} {self.entity_type}#{self.entity_id}"
