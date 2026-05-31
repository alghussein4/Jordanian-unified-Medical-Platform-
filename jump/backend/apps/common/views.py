import hmac
import os

from django.conf import settings
from django.http import HttpResponse
from django.views import View
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry, generate_latest, multiprocess
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AuditEntry
from .scoping import apply_moh_hospital_scope
from .scrape_canary import is_scrape_failure_armed
from .serializers import AuditEntrySerializer

# Loopback addresses are treated as "inside the deployment network": a
# request that arrives on 127.0.0.1 / ::1 has either been forwarded by a
# trusted local reverse proxy or originated from a sidecar scraper on the
# same host, so it is allowed without a bearer token. Anything else must
# present METRICS_SCRAPE_TOKEN.
_LOOPBACK_ADDRS = frozenset({"127.0.0.1", "::1"})


def _is_loopback(request) -> bool:
    # REMOTE_ADDR is the immediate peer. We deliberately do NOT trust
    # X-Forwarded-For here: a public client could spoof it. Operators who
    # terminate TLS at a reverse proxy and want the proxy host treated as
    # "internal" should set METRICS_SCRAPE_TOKEN and have the proxy add
    # the Authorization header.
    return (request.META.get("REMOTE_ADDR") or "") in _LOOPBACK_ADDRS


def _has_valid_token(request) -> bool:
    expected = getattr(settings, "METRICS_SCRAPE_TOKEN", None)
    if not expected:
        return False
    header = request.META.get("HTTP_AUTHORIZATION", "")
    if not header.lower().startswith("bearer "):
        return False
    provided = header.split(" ", 1)[1].strip()
    return hmac.compare_digest(provided, expected)


class MetricsView(View):
    """Expose counters in Prometheus text format, aggregated across workers.

    When ``PROMETHEUS_MULTIPROC_DIR`` is set (the production gunicorn
    setup, configured in Django settings), we build a fresh registry per
    scrape and let ``MultiProcessCollector`` fold every worker's shard
    files into one fleet-wide total. Without that env var (e.g. running
    ``manage.py`` ad hoc) we fall back to the process-local default
    registry.

    Access model:
      * Loopback (127.0.0.1 / ::1) is always allowed — covers same-host
        scrapers and local dev without configuration.
      * Any other client must send ``Authorization: Bearer <token>`` where
        the token matches the ``METRICS_SCRAPE_TOKEN`` setting.
      * If ``METRICS_SCRAPE_TOKEN`` is unset, non-loopback requests are
        rejected outright. This forces public deployments to either front
        the endpoint with a network ACL (and scrape via loopback) or set
        the token and configure their scraper.

    Counter values are operational, not sensitive, but enumeration leaks
    traffic shape (which actions and entity types the system handles, and
    roughly how often things fail), so the endpoint must not be reachable
    by anonymous public clients.
    """

    def get(self, request, *args, **kwargs):
        if not (_is_loopback(request) or _has_valid_token(request)):
            # 404 rather than 401 so a public scanner can't even confirm
            # the endpoint exists.
            return HttpResponse(status=404)
        # Staging-only metrics-scrape deadman canary failure injection.
        # When armed (and METRICS_SCRAPE_CANARY_ENABLED is set, checked
        # inside is_scrape_failure_armed), deliberately fail the scrape
        # with the same 404 a bad METRICS_SCRAPE_TOKEN produces so the
        # nightly canary can prove MetricsScrapeFailing still fires. This
        # branch is strictly gated and inert in production — see
        # apps/common/scrape_canary.py.
        if is_scrape_failure_armed():
            return HttpResponse(status=404)
        if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
            registry = CollectorRegistry()
            multiprocess.MultiProcessCollector(registry)
        else:
            registry = REGISTRY
        body = generate_latest(registry)
        return HttpResponse(body, content_type=CONTENT_TYPE_LATEST)

HISTORY_ALLOWED_ROLES = {"MOH", "DOCTOR", "HOSPITAL_COORDINATOR"}


class AuditHistoryView(generics.ListAPIView):
    """
    GET /api/v1/history/
    Returns audit log entries. MOH sees all; hospital staff see entries
    originating from their hospital only.

    Query params:
      entity_type  — filter by entity type (e.g. ClinicalNote, Patient)
      entity_id    — filter by entity primary key
      action       — filter by action substring (e.g. note, portal)
    """
    serializer_class = AuditEntrySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.role not in HISTORY_ALLOWED_ROLES:
            raise PermissionDenied("Access restricted to medical coordinators and doctors.")

        qs = AuditEntry.objects.select_related("actor_user")

        entity_type = self.request.query_params.get("entity_type")
        entity_id = self.request.query_params.get("entity_id")
        action = self.request.query_params.get("action")

        if entity_type:
            qs = qs.filter(entity_type=entity_type)
        if entity_id:
            qs = qs.filter(entity_id=str(entity_id))
        if action:
            qs = qs.filter(action__icontains=action)

        if user.role != "MOH":
            qs = qs.filter(actor_user__hospital=user.hospital)
        else:
            qs = apply_moh_hospital_scope(qs, self.request, "actor_user__hospital")

        return qs[:300]


class ClientConfigView(APIView):
    """
    GET /api/v1/config/

    Read-only client configuration. Exposes server-owned constants the
    frontend must agree with, so the UI never hardcodes a value that has to
    be kept manually in sync with the API. Currently serves the clinical-note
    body length limit straight from the serializer (the single source of
    truth). The values are non-sensitive, so this endpoint is public.
    """

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        # Imported lazily to avoid a module-load import cycle between the
        # common and patients apps.
        from apps.patients.serializers import CLINICAL_NOTE_BODY_MAX_LENGTH

        return Response({
            "clinical_note_body_max_length": CLINICAL_NOTE_BODY_MAX_LENGTH,
        })
