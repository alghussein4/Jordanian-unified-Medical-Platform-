"""Access-control tests for ``GET /api/v1/history/`` (``AuditHistoryView``).

The audit history exposes who-did-what across the platform, so its
authorization is security-sensitive on two axes:

  * **Role gating** — only the roles in
    ``apps.common.views.HISTORY_ALLOWED_ROLES`` (MOH, DOCTOR,
    HOSPITAL_COORDINATOR) may read the trail at all. Every other
    authenticated role (NURSE, LAB_TECH, RADIOLOGIST, NEUROLOGIST,
    PATIENT) must be refused, and anonymous clients must be rejected by
    authentication.
  * **Per-hospital scoping** — a non-MOH reader may only see
    ``AuditEntry`` rows whose ``actor_user`` belongs to *their own*
    hospital. Leaking one hospital's activity to another's staff would
    be a cross-tenant data exposure. MOH sees the whole fleet, but may
    optionally narrow to one hospital via ``?hospital=<id>``
    (``apply_moh_hospital_scope``).

These assertions pin the contract so a future refactor cannot quietly
widen who can read the audit trail or break the hospital-scoping filter.
"""

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Hospital
from apps.common.models import AuditEntry

_pwd = "pw-not-used-force-auth"

# Use a local in-memory cache and disable throttling so these tests don't
# depend on Redis being up (DRF throttles read through the cache backend).
LOCMEM_CACHE = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
}
NO_THROTTLE = {
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {},
}


def _make_hospital(name):
    return Hospital.objects.create(
        name_en=name,
        governorate="Amman",
    )


def _make_user(email, role, hospital=None):
    from apps.accounts.models import User

    return User.objects.create_user(
        email=email,
        password=_pwd,
        full_name=email.split("@")[0],
        role=role,
        hospital=hospital,
    )


def _make_entry(actor, action="patient.update", entity_type="Patient", entity_id="1"):
    return AuditEntry.objects.create(
        actor_user=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
    )


@override_settings(CACHES=LOCMEM_CACHE, REST_FRAMEWORK=NO_THROTTLE)
class AuditHistoryRoleGatingTest(TestCase):
    """Only HISTORY_ALLOWED_ROLES may read the audit trail."""

    def setUp(self):
        self.client = APIClient()
        self.hospital = _make_hospital("Gating Hospital")

    def test_anonymous_is_unauthorized(self):
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, 401)

    def test_disallowed_roles_get_403(self):
        # Every authenticated role NOT in HISTORY_ALLOWED_ROLES must be
        # refused, even though they pass IsAuthenticated.
        for i, role in enumerate(
            ["NURSE", "LAB_TECH", "RADIOLOGIST", "NEUROLOGIST", "PATIENT"]
        ):
            user = _make_user(f"denied{i}@example.com", role, hospital=self.hospital)
            self.client.force_authenticate(user=user)
            resp = self.client.get("/api/v1/history/")
            self.assertEqual(
                resp.status_code,
                403,
                f"role {role} should be forbidden from the audit history",
            )

    def test_allowed_roles_get_200(self):
        for i, role in enumerate(["MOH", "DOCTOR", "HOSPITAL_COORDINATOR"]):
            hospital = None if role == "MOH" else self.hospital
            user = _make_user(f"allowed{i}@example.com", role, hospital=hospital)
            self.client.force_authenticate(user=user)
            resp = self.client.get("/api/v1/history/")
            self.assertEqual(
                resp.status_code,
                200,
                f"role {role} should be allowed to read the audit history",
            )


@override_settings(CACHES=LOCMEM_CACHE, REST_FRAMEWORK=NO_THROTTLE)
class AuditHistoryHospitalScopingTest(TestCase):
    """Non-MOH readers see only their own hospital's entries; MOH sees all."""

    def setUp(self):
        self.client = APIClient()
        self.hospital_a = _make_hospital("Hospital A")
        self.hospital_b = _make_hospital("Hospital B")

        # Actors whose activity gets logged, one per hospital.
        self.actor_a = _make_user("actor.a@example.com", "DOCTOR", self.hospital_a)
        self.actor_b = _make_user("actor.b@example.com", "DOCTOR", self.hospital_b)

        # Three entries from A, two from B — distinct counts so a scoping
        # regression can't accidentally pass by symmetry.
        self.entries_a = [_make_entry(self.actor_a, entity_id=f"a{i}") for i in range(3)]
        self.entries_b = [_make_entry(self.actor_b, entity_id=f"b{i}") for i in range(2)]

    def _entry_ids(self, resp):
        return {row["id"] for row in resp.json()}

    def test_non_moh_sees_only_own_hospital(self):
        # A doctor at hospital A must see A's three entries and NONE of B's.
        reader = _make_user("reader.a@example.com", "DOCTOR", self.hospital_a)
        self.client.force_authenticate(user=reader)
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, 200)
        ids = self._entry_ids(resp)
        self.assertEqual(ids, {e.id for e in self.entries_a})
        self.assertTrue(ids.isdisjoint({e.id for e in self.entries_b}))

    def test_hospital_coordinator_scoped_to_own_hospital(self):
        # The scoping is role-independent for non-MOH: a coordinator at B
        # sees B's entries only.
        reader = _make_user("coord.b@example.com", "HOSPITAL_COORDINATOR", self.hospital_b)
        self.client.force_authenticate(user=reader)
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, 200)
        ids = self._entry_ids(resp)
        self.assertEqual(ids, {e.id for e in self.entries_b})

    def test_moh_sees_all_hospitals(self):
        reader = _make_user("moh@example.com", "MOH")
        self.client.force_authenticate(user=reader)
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, 200)
        ids = self._entry_ids(resp)
        all_ids = {e.id for e in self.entries_a} | {e.id for e in self.entries_b}
        self.assertEqual(ids, all_ids)

    def test_moh_can_scope_to_single_hospital(self):
        # apply_moh_hospital_scope: ?hospital=<id> narrows MOH to one facility.
        reader = _make_user("moh.scoped@example.com", "MOH")
        self.client.force_authenticate(user=reader)
        resp = self.client.get(f"/api/v1/history/?hospital={self.hospital_a.id}")
        self.assertEqual(resp.status_code, 200)
        ids = self._entry_ids(resp)
        self.assertEqual(ids, {e.id for e in self.entries_a})
        self.assertTrue(ids.isdisjoint({e.id for e in self.entries_b}))
