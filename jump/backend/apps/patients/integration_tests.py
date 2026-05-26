"""
Integration & system-level tests for the 3-Day Action Plan features.

Covers:
  - Cross-feature flows: note → audit trail → urgency escalation
  - Full request/response cycles through serializers, views, DB
  - Role-boundary enforcement across all four features together
  - Awareness portal completeness as a standalone public system
  - Full patient lifecycle: admission → note → critical → audit trail
"""

from datetime import date

from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Hospital, User
from apps.common.models import AuditEntry
from apps.patients.models import Patient

NO_THROTTLE = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {},
}

_ctr = [0]

def _uid():
    _ctr[0] += 1
    return _ctr[0]

def make_hospital(name=None):
    n = name or f"Hospital {_uid()}"
    return Hospital.objects.create(
        name_en=n, name_ar="مستشفى", governorate="Amman", is_transplant_authorized=True
    )

def make_user(hospital, role, email=None):
    i = _uid()
    u = User.objects.create(
        email=email or f"u{i}@test.jo",
        full_name=f"User {i}",
        role=role,
        hospital=hospital,
    )
    u.set_password("TestPass!1")
    u.save()
    return u

def make_patient(hospital, urgency="routine"):
    i = _uid()
    return Patient.objects.create(
        national_id=f"TST{i:010d}",
        full_name_en="Test Patient",
        full_name_ar="مريض تجريبي",
        dob=date(1990, 1, 1),
        blood_type="O+",
        sex="M",
        governorate="Amman",
        hospital=hospital,
        urgency=urgency,
    )


# ─── Integration: Note → Audit Trail ──────────────────────────────────────────

@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class NoteAuditIntegrationTest(TestCase):
    """Every note creation must produce an AuditEntry with correct metadata."""

    def setUp(self):
        self.hospital = make_hospital()
        self.doctor = make_user(self.hospital, "DOCTOR")
        self.patient = make_patient(self.hospital)
        self.client = APIClient()
        self.client.force_authenticate(user=self.doctor)

    def test_note_creates_audit_entry(self):
        before = AuditEntry.objects.count()
        self.client.post(
            f"/api/v1/patients/{self.patient.pk}/notes/",
            {"body": "Cardiac finding", "kind": "critical_alert", "is_critical": True},
            format="json",
        )
        self.assertEqual(AuditEntry.objects.count(), before + 1)

    def test_audit_entry_has_correct_actor_and_entity_type(self):
        self.client.post(
            f"/api/v1/patients/{self.patient.pk}/notes/",
            {"body": "BP spike", "kind": "critical_alert", "is_critical": True},
            format="json",
        )
        entry = AuditEntry.objects.latest("occurred_at")
        self.assertEqual(entry.actor_user, self.doctor)
        self.assertEqual(entry.entity_type, "ClinicalNote")
        self.assertEqual(entry.action, "note.create")

    def test_audit_entry_after_field_contains_is_critical(self):
        self.client.post(
            f"/api/v1/patients/{self.patient.pk}/notes/",
            {"body": "Critical note", "kind": "critical_alert", "is_critical": True},
            format="json",
        )
        entry = AuditEntry.objects.latest("occurred_at")
        self.assertTrue(entry.after.get("is_critical"))

    def test_audit_entry_visible_in_history_endpoint(self):
        self.client.post(
            f"/api/v1/patients/{self.patient.pk}/notes/",
            {"body": "BP spike", "kind": "critical_alert", "is_critical": True},
            format="json",
        )
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, 200)
        actions = [e["action"] for e in resp.data]
        self.assertIn("note.create", actions)

    def test_multiple_notes_each_get_own_audit_entry(self):
        before = AuditEntry.objects.count()
        for body in ["Note A", "Note B", "Note C"]:
            self.client.post(
                f"/api/v1/patients/{self.patient.pk}/notes/",
                {"body": body, "kind": "general", "is_critical": False},
                format="json",
            )
        self.assertEqual(AuditEntry.objects.count(), before + 3)


# ─── Integration: Urgency escalation reflected in API ─────────────────────────

@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class UrgencyEscalationIntegrationTest(TestCase):
    """Adding critical notes must raise critical_notes_count; urgency field persists."""

    def setUp(self):
        self.hospital = make_hospital()
        self.doctor = make_user(self.hospital, "DOCTOR")
        self.patient = make_patient(self.hospital, urgency="urgent")
        self.client = APIClient()
        self.client.force_authenticate(user=self.doctor)

    def test_critical_notes_count_increments_per_note(self):
        for i in range(3):
            self.client.post(
                f"/api/v1/patients/{self.patient.pk}/notes/",
                {"body": f"Alert {i}", "kind": "critical_alert", "is_critical": True},
                format="json",
            )
        resp = self.client.get(f"/api/v1/patients/{self.patient.pk}/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["critical_notes_count"], 3)

    def test_non_critical_notes_do_not_affect_critical_count(self):
        for i in range(3):
            self.client.post(
                f"/api/v1/patients/{self.patient.pk}/notes/",
                {"body": f"General {i}", "kind": "general", "is_critical": False},
                format="json",
            )
        resp = self.client.get(f"/api/v1/patients/{self.patient.pk}/")
        self.assertEqual(resp.data["critical_notes_count"], 0)

    def test_urgency_field_preserved_after_note_creation(self):
        self.client.post(
            f"/api/v1/patients/{self.patient.pk}/notes/",
            {"body": "Urgent note", "kind": "general", "is_critical": False},
            format="json",
        )
        resp = self.client.get(f"/api/v1/patients/{self.patient.pk}/")
        self.assertEqual(resp.data["urgency"], "urgent")

    def test_patient_list_reflects_critical_notes_count(self):
        self.client.post(
            f"/api/v1/patients/{self.patient.pk}/notes/",
            {"body": "Critical finding", "kind": "critical_alert", "is_critical": True},
            format="json",
        )
        resp = self.client.get("/api/v1/patients/")
        self.assertEqual(resp.status_code, 200)
        patient_data = next(p for p in resp.data if p["id"] == self.patient.pk)
        self.assertGreaterEqual(patient_data["critical_notes_count"], 1)


# ─── Integration: Role boundaries across all 4 features ──────────────────────

@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class RoleBoundaryIntegrationTest(TestCase):
    """Lab tech must be blocked from notes AND history; MOH/DOCTOR must pass."""

    def setUp(self):
        self.hospital = make_hospital()
        self.doctor = make_user(self.hospital, "DOCTOR")
        self.lab_tech = make_user(self.hospital, "LAB_TECH")
        self.moh = make_user(self.hospital, "MOH")
        self.patient = make_patient(self.hospital)
        self.client = APIClient()

    def test_lab_tech_blocked_from_notes_and_history(self):
        self.client.force_authenticate(user=self.lab_tech)
        r1 = self.client.post(
            f"/api/v1/patients/{self.patient.pk}/notes/",
            {"body": "x", "kind": "general", "is_critical": False},
            format="json",
        )
        r2 = self.client.get("/api/v1/history/")
        self.assertEqual(r1.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(r2.status_code, status.HTTP_403_FORBIDDEN)

    def test_moh_can_read_notes_and_history(self):
        # seed a note via doctor first
        self.client.force_authenticate(user=self.doctor)
        self.client.post(
            f"/api/v1/patients/{self.patient.pk}/notes/",
            {"body": "MOH visible note", "kind": "critical_alert", "is_critical": True},
            format="json",
        )
        self.client.force_authenticate(user=self.moh)
        r1 = self.client.get(f"/api/v1/patients/{self.patient.pk}/notes/")
        r2 = self.client.get("/api/v1/history/")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertGreaterEqual(len(r2.data), 1)

    def test_unauthenticated_blocked_from_all_protected_endpoints(self):
        self.client.logout()
        for url in [
            f"/api/v1/patients/{self.patient.pk}/notes/",
            "/api/v1/history/",
            f"/api/v1/patients/{self.patient.pk}/",
            "/api/v1/patients/",
        ]:
            resp = self.client.get(url)
            self.assertIn(
                resp.status_code,
                [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
                msg=f"{url} should require auth",
            )

    def test_awareness_public_while_protected_endpoints_require_auth(self):
        self.client.logout()
        public = self.client.get("/api/v1/portal/awareness")
        protected = self.client.get("/api/v1/patients/")
        self.assertEqual(public.status_code, 200)
        self.assertIn(protected.status_code, [401, 403])


# ─── Integration: Note ordering ───────────────────────────────────────────────

@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class NoteOrderingIntegrationTest(TestCase):
    """Notes must be returned newest-first regardless of creation order."""

    def setUp(self):
        self.hospital = make_hospital()
        self.doctor = make_user(self.hospital, "DOCTOR")
        self.patient = make_patient(self.hospital)
        self.client = APIClient()
        self.client.force_authenticate(user=self.doctor)

    def test_notes_returned_newest_first(self):
        for body in ["First note", "Second note", "Third note"]:
            self.client.post(
                f"/api/v1/patients/{self.patient.pk}/notes/",
                {"body": body, "kind": "general", "is_critical": False},
                format="json",
            )
        resp = self.client.get(f"/api/v1/patients/{self.patient.pk}/notes/")
        self.assertEqual(resp.status_code, 200)
        bodies = [n["body"] for n in resp.data]
        self.assertEqual(bodies[0], "Third note")
        self.assertEqual(bodies[-1], "First note")

    def test_mixed_critical_and_non_critical_notes_all_appear(self):
        self.client.post(f"/api/v1/patients/{self.patient.pk}/notes/",
                         {"body": "Normal", "kind": "general", "is_critical": False}, format="json")
        self.client.post(f"/api/v1/patients/{self.patient.pk}/notes/",
                         {"body": "Critical", "kind": "critical_alert", "is_critical": True}, format="json")
        resp = self.client.get(f"/api/v1/patients/{self.patient.pk}/notes/")
        self.assertEqual(len(resp.data), 2)
        flags = [n["is_critical"] for n in resp.data]
        self.assertIn(True, flags)
        self.assertIn(False, flags)


# ─── Integration: Audit history filtering ────────────────────────────────────

@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class AuditFilterIntegrationTest(TestCase):
    """History endpoint filters must narrow results correctly."""

    def setUp(self):
        self.hospital = make_hospital()
        self.doctor = make_user(self.hospital, "DOCTOR")
        self.patient = make_patient(self.hospital)
        self.client = APIClient()
        self.client.force_authenticate(user=self.doctor)
        # 2 note.create entries
        for i in range(2):
            self.client.post(
                f"/api/v1/patients/{self.patient.pk}/notes/",
                {"body": f"Note {i}", "kind": "critical_alert", "is_critical": True},
                format="json",
            )
        # 1 manual Patient entry
        AuditEntry.objects.create(
            actor_user=self.doctor,
            action="patient_updated",
            entity_type="Patient",
            entity_id=str(self.patient.pk),
        )

    def test_filter_by_entity_type_clinicalnote(self):
        resp = self.client.get("/api/v1/history/?entity_type=ClinicalNote")
        self.assertEqual(resp.status_code, 200)
        types = {e["entity_type"] for e in resp.data}
        self.assertEqual(types, {"ClinicalNote"})

    def test_filter_by_entity_type_patient(self):
        resp = self.client.get("/api/v1/history/?entity_type=Patient")
        self.assertEqual(resp.status_code, 200)
        for entry in resp.data:
            self.assertEqual(entry["entity_type"], "Patient")

    def test_filter_by_action_substring(self):
        resp = self.client.get("/api/v1/history/?action=note")
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(len(resp.data), 2)
        for entry in resp.data:
            self.assertIn("note", entry["action"].lower())

    def test_unfiltered_returns_all_entries(self):
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(len(resp.data), 3)


# ─── System: Full patient lifecycle ──────────────────────────────────────────

@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class PatientLifecycleSystemTest(TestCase):
    """
    System test: nurse and doctor add notes to a patient →
    audit trail records every action → MOH sees the full picture →
    public awareness portal works throughout.
    """

    def setUp(self):
        self.hospital = make_hospital("Central Hospital")
        self.doctor = make_user(self.hospital, "DOCTOR")
        self.nurse = make_user(self.hospital, "NURSE")
        self.moh = make_user(self.hospital, "MOH")
        self.patient = make_patient(self.hospital)
        self.client = APIClient()

    def test_full_lifecycle(self):
        # Step 1: nurse adds a general note
        self.client.force_authenticate(user=self.nurse)
        r = self.client.post(f"/api/v1/patients/{self.patient.pk}/notes/",
                             {"body": "Stable on admission", "kind": "general", "is_critical": False},
                             format="json")
        self.assertEqual(r.status_code, 201)

        # Step 2: doctor adds a critical note
        self.client.force_authenticate(user=self.doctor)
        r = self.client.post(f"/api/v1/patients/{self.patient.pk}/notes/",
                             {"body": "Sudden BP drop", "kind": "critical_alert", "is_critical": True},
                             format="json")
        self.assertEqual(r.status_code, 201)

        # Step 3: detail shows 1 critical note
        detail = self.client.get(f"/api/v1/patients/{self.patient.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["critical_notes_count"], 1)

        # Step 4: notes list has 2 notes, newest (critical) first
        notes = self.client.get(f"/api/v1/patients/{self.patient.pk}/notes/")
        self.assertEqual(len(notes.data), 2)
        self.assertTrue(notes.data[0]["is_critical"])
        self.assertFalse(notes.data[1]["is_critical"])

        # Step 5: audit trail has 2 note.create entries
        history = self.client.get("/api/v1/history/")
        self.assertEqual(history.status_code, 200)
        note_entries = [e for e in history.data if e["action"] == "note.create"]
        self.assertEqual(len(note_entries), 2)

        # Step 6: MOH sees the same audit trail
        self.client.force_authenticate(user=self.moh)
        moh_history = self.client.get("/api/v1/history/")
        self.assertEqual(moh_history.status_code, 200)
        self.assertGreaterEqual(len(moh_history.data), 2)

        # Step 7: public awareness portal works throughout
        self.client.logout()
        awareness = self.client.get("/api/v1/portal/awareness")
        self.assertEqual(awareness.status_code, 200)
        self.assertIn("hero", awareness.data)
        self.assertIn("organs", awareness.data)


# ─── System: Awareness portal completeness ────────────────────────────────────

class AwarenessPortalSystemTest(TestCase):
    """Awareness portal must serve a complete, well-formed response with no auth."""

    def setUp(self):
        self.client = APIClient()

    def test_all_sections_present_and_non_empty(self):
        resp = self.client.get("/api/v1/portal/awareness")
        self.assertEqual(resp.status_code, 200)
        for key in ["hero", "statistics", "process_steps", "educational_sections", "organs"]:
            self.assertIn(key, resp.data, msg=f"Missing section: {key}")
        self.assertGreaterEqual(len(resp.data["process_steps"]), 3)
        self.assertGreaterEqual(len(resp.data["educational_sections"]), 2)
        # Jordan's programme covers kidney + liver only.
        self.assertGreaterEqual(len(resp.data["organs"]), 2)

    def test_hero_has_title(self):
        resp = self.client.get("/api/v1/portal/awareness")
        hero = resp.data["hero"]
        self.assertTrue(
            "title" in hero or "title_en" in hero,
            msg=f"Hero missing title: {list(hero.keys())}",
        )

    def test_organs_have_key_and_en_fields(self):
        resp = self.client.get("/api/v1/portal/awareness")
        for organ in resp.data["organs"]:
            self.assertIn("key", organ, msg=f"Organ missing key: {organ}")
            self.assertIn("en", organ, msg=f"Organ missing en: {organ}")

    def test_process_steps_have_step_field(self):
        resp = self.client.get("/api/v1/portal/awareness")
        for step in resp.data["process_steps"]:
            self.assertIn("step", step, msg=f"Step missing step field: {step}")

    def test_process_steps_are_sequentially_ordered(self):
        resp = self.client.get("/api/v1/portal/awareness")
        step_numbers = [s["step"] for s in resp.data["process_steps"]]
        self.assertEqual(step_numbers, sorted(step_numbers))

    def test_educational_sections_have_content(self):
        resp = self.client.get("/api/v1/portal/awareness")
        for section in resp.data["educational_sections"]:
            has_content = "body_en" in section or "items" in section
            self.assertTrue(has_content, msg=f"Section missing content: {list(section.keys())}")

    def test_no_auth_required(self):
        resp = APIClient().get("/api/v1/portal/awareness")
        self.assertEqual(resp.status_code, 200)


# ─── System: Priority mode across all three urgency levels ───────────────────

@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class PriorityModeSystemTest(TestCase):
    """All three urgency levels must coexist and be independently tracked."""

    def setUp(self):
        self.hospital = make_hospital()
        self.doctor = make_user(self.hospital, "DOCTOR")
        self.routine = make_patient(self.hospital, urgency="routine")
        self.urgent = make_patient(self.hospital, urgency="urgent")
        self.critical = make_patient(self.hospital, urgency="critical")
        self.client = APIClient()
        self.client.force_authenticate(user=self.doctor)

    def test_all_urgency_levels_in_list(self):
        resp = self.client.get("/api/v1/patients/")
        self.assertEqual(resp.status_code, 200)
        urgencies = {p["urgency"] for p in resp.data}
        self.assertIn("routine", urgencies)
        self.assertIn("urgent", urgencies)
        self.assertIn("critical", urgencies)

    def test_critical_patient_starts_with_zero_critical_notes(self):
        resp = self.client.get(f"/api/v1/patients/{self.critical.pk}/")
        self.assertEqual(resp.data["urgency"], "critical")
        self.assertEqual(resp.data["critical_notes_count"], 0)

    def test_critical_note_on_routine_patient_increments_count_not_urgency(self):
        self.client.post(
            f"/api/v1/patients/{self.routine.pk}/notes/",
            {"body": "Unexpected finding", "kind": "critical_alert", "is_critical": True},
            format="json",
        )
        resp = self.client.get(f"/api/v1/patients/{self.routine.pk}/")
        self.assertEqual(resp.data["urgency"], "routine")
        self.assertEqual(resp.data["critical_notes_count"], 1)

    def test_critical_notes_are_patient_scoped(self):
        self.client.post(
            f"/api/v1/patients/{self.urgent.pk}/notes/",
            {"body": "Urgent escalation", "kind": "critical_alert", "is_critical": True},
            format="json",
        )
        self.assertEqual(
            self.client.get(f"/api/v1/patients/{self.routine.pk}/").data["critical_notes_count"], 0
        )
        self.assertEqual(
            self.client.get(f"/api/v1/patients/{self.critical.pk}/").data["critical_notes_count"], 0
        )
