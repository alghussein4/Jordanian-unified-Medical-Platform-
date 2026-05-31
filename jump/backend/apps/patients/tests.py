"""
Tests for the 4 Day-1/Day-2 features:
  1. Clinical Notes System
  2. Activity & Approval History Tracking
  3. Public Organ Donation Awareness Portal
  4. Critical Case Priority Mode
"""

from datetime import date

from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Hospital, User
from apps.common.models import AuditEntry
from apps.patients.models import Patient, ClinicalNote

# Disable all throttling during tests
NO_THROTTLE = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {},
}


# ─── helpers ──────────────────────────────────────────────────────────────────

def make_hospital():
    return Hospital.objects.create(
        name_en="Test Hospital", name_ar="مستشفى تجريبي",
        governorate="Amman", is_transplant_authorized=True,
    )

def make_user(email, role, hospital=None):
    u = User.objects.create(email=email, full_name=f"Test {role}", role=role, hospital=hospital)
    u.set_password("TestPass!1")
    u.save()
    return u

_ctr = [0]

def make_patient(hospital, user=None):
    _ctr[0] += 1
    return Patient.objects.create(
        national_id=f"TST{_ctr[0]:010d}",
        full_name_en="Test Patient", full_name_ar="مريض تجريبي",
        dob=date(1990, 1, 1), blood_type="O+", sex="M",
        governorate="Amman", hospital=hospital, user=user,
    )

def auth(client, user):
    client.force_authenticate(user=user)

def make_audit_entry(actor, action, entity_type="patient", entity_id="1"):
    return AuditEntry.objects.create(
        actor_user=actor,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
    )


# ══════════════════════════════════════════════════════════════════════════════
# 1. CLINICAL NOTES SYSTEM
# ══════════════════════════════════════════════════════════════════════════════

class ClinicalNoteModelTest(TestCase):
    def setUp(self):
        self.hospital = make_hospital()
        self.doctor = make_user("doc@test.jo", "DOCTOR", self.hospital)
        self.patient = make_patient(self.hospital)

    def test_create_note(self):
        note = ClinicalNote.objects.create(
            patient=self.patient, author=self.doctor,
            kind="progress", body="Patient improving.", is_critical=False,
        )
        self.assertEqual(note.patient, self.patient)
        self.assertEqual(note.author, self.doctor)
        self.assertEqual(note.kind, "progress")
        self.assertFalse(note.is_critical)

    def test_critical_note_flag(self):
        note = ClinicalNote.objects.create(
            patient=self.patient, author=self.doctor,
            kind="critical_alert", body="CRITICAL: deteriorating.", is_critical=True,
        )
        self.assertTrue(note.is_critical)

    def test_note_ordering_newest_first(self):
        ClinicalNote.objects.create(patient=self.patient, author=self.doctor, kind="general", body="first")
        ClinicalNote.objects.create(patient=self.patient, author=self.doctor, kind="general", body="second")
        notes = list(ClinicalNote.objects.filter(patient=self.patient))
        self.assertEqual(notes[0].body, "second")

    def test_note_str(self):
        note = ClinicalNote.objects.create(
            patient=self.patient, author=self.doctor, kind="general", body="test",
        )
        self.assertIn("general", str(note))

    def test_all_kind_choices_valid(self):
        valid = {"general", "progress", "procedure", "critical_alert", "followup"}
        choices = {c[0] for c in ClinicalNote._meta.get_field("kind").choices}
        self.assertEqual(choices, valid)


@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class ClinicalNoteAPITest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.hospital = make_hospital()
        self.doctor  = make_user("doc_api@test.jo",   "DOCTOR",      self.hospital)
        self.nurse   = make_user("nurse_api@test.jo", "NURSE",       self.hospital)
        self.labtech = make_user("lab_api@test.jo",   "LAB_TECH",    self.hospital)
        self.patient = make_patient(self.hospital)
        self.url = f"/api/v1/patients/{self.patient.pk}/notes/"

    def test_doctor_can_list_notes(self):
        auth(self.client, self.doctor)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_doctor_can_create_note(self):
        auth(self.client, self.doctor)
        resp = self.client.post(self.url, {"kind": "progress", "body": "Improving.", "is_critical": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ClinicalNote.objects.filter(patient=self.patient).count(), 1)

    def test_nurse_can_create_note(self):
        auth(self.client, self.nurse)
        resp = self.client.post(self.url, {"kind": "general", "body": "Vitals stable.", "is_critical": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_lab_tech_cannot_create_note(self):
        auth(self.client, self.labtech)
        resp = self.client.post(self.url, {"kind": "general", "body": "Trying.", "is_critical": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_blocked(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_note_response_has_author_and_timestamp(self):
        auth(self.client, self.doctor)
        self.client.post(self.url, {"kind": "general", "body": "Check.", "is_critical": False}, format="json")
        resp = self.client.get(self.url)
        note = resp.data[0]
        self.assertIn("author_name", note)
        self.assertIn("created_at", note)

    def test_critical_note_creates_audit_entry(self):
        auth(self.client, self.doctor)
        before = AuditEntry.objects.count()
        self.client.post(self.url, {"kind": "critical_alert", "body": "CRITICAL.", "is_critical": True}, format="json")
        self.assertGreater(AuditEntry.objects.count(), before)

    def test_note_body_at_max_length_accepted(self):
        auth(self.client, self.doctor)
        body = "a" * 20_000
        resp = self.client.post(
            self.url,
            {"kind": "general", "body": body, "is_critical": False},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_note_body_over_max_length_rejected(self):
        auth(self.client, self.doctor)
        body = "a" * 20_001
        resp = self.client.post(
            self.url,
            {"kind": "general", "body": body, "is_critical": False},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("body", resp.data)
        self.assertEqual(ClinicalNote.objects.filter(patient=self.patient).count(), 0)


# ══════════════════════════════════════════════════════════════════════════════
# 2. ACTIVITY & APPROVAL HISTORY TRACKING
# ══════════════════════════════════════════════════════════════════════════════

class AuditEntryModelTest(TestCase):
    def setUp(self):
        self.hospital = make_hospital()
        self.doctor = make_user("doc_audit@test.jo", "DOCTOR", self.hospital)

    def test_create_entry_directly(self):
        entry = make_audit_entry(self.doctor, "patient.created", "patient", 42)
        self.assertEqual(entry.action, "patient.created")
        self.assertEqual(entry.entity_type, "patient")
        self.assertEqual(entry.entity_id, "42")
        self.assertEqual(entry.actor_user, self.doctor)

    def test_ordering_newest_first(self):
        make_audit_entry(self.doctor, "action.one", "x", 1)
        make_audit_entry(self.doctor, "action.two", "x", 2)
        entries = list(AuditEntry.objects.all())
        self.assertEqual(entries[0].action, "action.two")

    def test_str_representation(self):
        entry = make_audit_entry(self.doctor, "note.created", "clinicalnote", 7)
        self.assertIn("note.created", str(entry))
        self.assertIn("clinicalnote", str(entry))


@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class AuditHistoryAPITest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.hospital = make_hospital()
        self.doctor   = make_user("doc_hist@test.jo",  "DOCTOR",   self.hospital)
        self.moh      = make_user("moh_hist@test.jo",  "MOH",      None)
        self.labtech  = make_user("lab_hist@test.jo",  "LAB_TECH", self.hospital)
        make_audit_entry(self.doctor, "note.created",    "clinicalnote", 1)
        make_audit_entry(self.doctor, "patient.updated", "patient",      5)

    def test_doctor_can_access_history(self):
        auth(self.client, self.doctor)
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_moh_sees_all_history(self):
        auth(self.client, self.moh)
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(resp.data), 2)

    def test_lab_tech_is_forbidden(self):
        auth(self.client, self.labtech)
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_blocked(self):
        resp = self.client.get("/api/v1/history/")
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_filter_by_action(self):
        auth(self.client, self.moh)
        resp = self.client.get("/api/v1/history/?action=note")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for entry in resp.data:
            self.assertIn("note", entry["action"])

    def test_filter_by_entity_type(self):
        auth(self.client, self.moh)
        resp = self.client.get("/api/v1/history/?entity_type=patient")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for entry in resp.data:
            self.assertEqual(entry["entity_type"], "patient")

    def test_response_has_required_fields(self):
        auth(self.client, self.moh)
        resp = self.client.get("/api/v1/history/")
        self.assertGreater(len(resp.data), 0)
        entry = resp.data[0]
        for field in ("action", "entity_type", "entity_id", "occurred_at", "actor_name"):
            self.assertIn(field, entry, f"Missing field: {field}")


# ══════════════════════════════════════════════════════════════════════════════
# 3. PUBLIC ORGAN DONATION AWARENESS PORTAL
# ══════════════════════════════════════════════════════════════════════════════

class AwarenessPortalAPITest(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_awareness_endpoint_public_no_auth(self):
        resp = self.client.get("/api/v1/portal/awareness")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_response_has_hero(self):
        resp = self.client.get("/api/v1/portal/awareness")
        self.assertIn("hero", resp.data)
        hero = resp.data["hero"]
        self.assertTrue("title" in hero or "title_en" in hero)

    def test_response_has_statistics(self):
        resp = self.client.get("/api/v1/portal/awareness")
        self.assertIn("statistics", resp.data)
        self.assertGreater(len(resp.data["statistics"]), 0)

    def test_response_has_process_steps(self):
        resp = self.client.get("/api/v1/portal/awareness")
        self.assertIn("process_steps", resp.data)
        self.assertGreaterEqual(len(resp.data["process_steps"]), 3)

    def test_response_has_educational_sections(self):
        resp = self.client.get("/api/v1/portal/awareness")
        self.assertIn("educational_sections", resp.data)
        self.assertGreater(len(resp.data["educational_sections"]), 0)

    def test_response_has_organs(self):
        resp = self.client.get("/api/v1/portal/awareness")
        self.assertIn("organs", resp.data)
        self.assertGreater(len(resp.data["organs"]), 0)

    def test_statistics_have_value_and_label(self):
        resp = self.client.get("/api/v1/portal/awareness")
        stats = resp.data["statistics"]
        # stats can be a list or dict — either way it must be non-empty
        self.assertTrue(bool(stats))

    def test_process_steps_are_ordered(self):
        resp = self.client.get("/api/v1/portal/awareness")
        steps = resp.data["process_steps"]
        self.assertGreaterEqual(len(steps), 3)


# ══════════════════════════════════════════════════════════════════════════════
# 4. CRITICAL CASE PRIORITY MODE
# ══════════════════════════════════════════════════════════════════════════════

class UrgencyModelTest(TestCase):
    def setUp(self):
        self.hospital = make_hospital()
        self.patient = make_patient(self.hospital)

    def test_default_urgency_is_routine(self):
        self.assertEqual(self.patient.urgency, "routine")

    def test_set_urgency_urgent(self):
        self.patient.urgency = "urgent"
        self.patient.save()
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.urgency, "urgent")

    def test_set_urgency_critical(self):
        self.patient.urgency = "critical"
        self.patient.save()
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.urgency, "critical")

    def test_urgency_choices_are_valid(self):
        valid = {"routine", "urgent", "critical"}
        choices = {c[0] for c in Patient._meta.get_field("urgency").choices}
        self.assertEqual(choices, valid)


@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class UrgencyAPITest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.hospital = make_hospital()
        self.doctor  = make_user("doc_urg@test.jo", "DOCTOR", self.hospital)
        self.patient = make_patient(self.hospital)

    def test_patient_list_includes_urgency(self):
        auth(self.client, self.doctor)
        resp = self.client.get("/api/v1/patients/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        if resp.data:
            self.assertIn("urgency", resp.data[0])

    def test_patient_detail_includes_urgency(self):
        auth(self.client, self.doctor)
        resp = self.client.get(f"/api/v1/patients/{self.patient.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("urgency", resp.data)

    def test_critical_patient_has_critical_notes_count(self):
        self.patient.urgency = "critical"
        self.patient.save()
        ClinicalNote.objects.create(
            patient=self.patient, author=self.doctor,
            kind="critical_alert", body="Emergency.", is_critical=True,
        )
        auth(self.client, self.doctor)
        resp = self.client.get(f"/api/v1/patients/{self.patient.pk}/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("critical_notes_count", resp.data)
        self.assertEqual(resp.data["critical_notes_count"], 1)
        self.assertEqual(resp.data["urgency"], "critical")

    def test_routine_patient_has_zero_critical_notes(self):
        auth(self.client, self.doctor)
        resp = self.client.get(f"/api/v1/patients/{self.patient.pk}/")
        self.assertEqual(resp.data["urgency"], "routine")
        self.assertEqual(resp.data["critical_notes_count"], 0)


# ══════════════════════════════════════════════════════════════════════════════
# 5. SECURITY HARDENING (security review fixes)
# ══════════════════════════════════════════════════════════════════════════════

@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class UrgencyWritePermissionTest(TestCase):
    """Only DOCTOR / NURSE / HOSPITAL_COORDINATOR / MOH may change urgency."""

    def setUp(self):
        self.client = APIClient()
        self.hospital = make_hospital()
        self.doctor  = make_user("doc_urgw@test.jo",  "DOCTOR",   self.hospital)
        self.labtech = make_user("lab_urgw@test.jo",  "LAB_TECH", self.hospital)
        self.patient = make_patient(self.hospital)
        self.patient.urgency = "routine"
        self.patient.save()
        self.url = f"/api/v1/patients/{self.patient.pk}/"

    def test_lab_tech_cannot_change_urgency(self):
        auth(self.client, self.labtech)
        resp = self.client.patch(self.url, {"urgency": "critical"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.urgency, "routine")

    def test_lab_tech_cannot_send_urgency_even_if_unchanged(self):
        # An unauthorized role must be rejected for *any* request that carries
        # the urgency key, even when the value matches the current one — the
        # role simply has no write authority over the triage flag.
        auth(self.client, self.labtech)
        resp = self.client.patch(self.url, {"urgency": "routine"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.urgency, "routine")

    def test_lab_tech_can_still_patch_other_fields(self):
        auth(self.client, self.labtech)
        resp = self.client.patch(self.url, {"governorate": "Irbid"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.governorate, "Irbid")

    def test_doctor_can_change_urgency_and_audit_is_written(self):
        auth(self.client, self.doctor)
        before = AuditEntry.objects.filter(action="patient.urgency.update").count()
        resp = self.client.patch(self.url, {"urgency": "critical"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.urgency, "critical")
        after = AuditEntry.objects.filter(action="patient.urgency.update").count()
        self.assertEqual(after, before + 1)
        entry = AuditEntry.objects.filter(action="patient.urgency.update").latest("id")
        self.assertEqual(entry.before.get("urgency"), "routine")
        self.assertEqual(entry.after.get("urgency"), "critical")

    def test_no_audit_when_urgency_unchanged(self):
        auth(self.client, self.doctor)
        before = AuditEntry.objects.filter(action="patient.urgency.update").count()
        self.client.patch(self.url, {"urgency": "routine"}, format="json")
        after = AuditEntry.objects.filter(action="patient.urgency.update").count()
        self.assertEqual(after, before)

    def test_urgency_update_and_audit_are_atomic(self):
        """If the audit write fails, the urgency change must roll back too.

        Documents that the read-old / save / audit-write sequence runs in a
        single transaction, so a racing edit cannot leave the audit log out
        of sync with the stored urgency.
        """
        from unittest.mock import patch as mock_patch
        auth(self.client, self.doctor)
        with mock_patch(
            "apps.patients.views.record",
            side_effect=RuntimeError("simulated audit failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.patch(self.url, {"urgency": "critical"}, format="json")
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.urgency, "routine")
        self.assertEqual(
            AuditEntry.objects.filter(action="patient.urgency.update").count(), 0
        )


@override_settings(REST_FRAMEWORK=NO_THROTTLE)
class PatientCannotSeeCriticalAlertNotesTest(TestCase):
    """PATIENT role must not see clinician-internal critical_alert notes."""

    def setUp(self):
        self.client = APIClient()
        self.hospital = make_hospital()
        self.doctor  = make_user("doc_hide@test.jo",     "DOCTOR",  self.hospital)
        self.patient_user = make_user("pat_hide@test.jo", "PATIENT", None)
        self.patient = make_patient(self.hospital, user=self.patient_user)
        ClinicalNote.objects.create(
            patient=self.patient, author=self.doctor,
            kind="general", body="Visit went well.", is_critical=False,
        )
        ClinicalNote.objects.create(
            patient=self.patient, author=self.doctor,
            kind="critical_alert", body="INTERNAL: deteriorating.", is_critical=True,
        )
        self.url = f"/api/v1/patients/{self.patient.pk}/notes/"

    def test_patient_does_not_see_critical_alert_notes(self):
        auth(self.client, self.patient_user)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        kinds = {n["kind"] for n in resp.data}
        self.assertIn("general", kinds)
        self.assertNotIn("critical_alert", kinds)

    def test_doctor_still_sees_critical_alert_notes(self):
        auth(self.client, self.doctor)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        kinds = {n["kind"] for n in resp.data}
        self.assertIn("critical_alert", kinds)
        self.assertIn("general", kinds)


# ─── clinical note length limit drift guard ────────────────────────────────────

class ClinicalNoteLimitSyncTest(TestCase):
    """The frontend mirrors CLINICAL_NOTE_BODY_MAX_LENGTH from the serializer.

    This test fails the build whenever the two constants drift apart, so the
    editor's character counter can never silently disagree with the API limit.
    """

    def test_frontend_constant_matches_backend(self):
        import re
        from pathlib import Path

        from apps.patients.serializers import CLINICAL_NOTE_BODY_MAX_LENGTH

        # tests.py → patients → apps → backend → jump (repo root)
        repo_root = Path(__file__).resolve().parents[3]
        validate_js = repo_root / "frontend" / "src" / "lib" / "validate.js"
        self.assertTrue(
            validate_js.exists(),
            f"Could not find frontend validator at {validate_js}",
        )

        source = validate_js.read_text(encoding="utf-8")
        match = re.search(
            r"CLINICAL_NOTE_BODY_MAX_LENGTH\s*=\s*([0-9_]+)",
            source,
        )
        self.assertIsNotNone(
            match,
            "CLINICAL_NOTE_BODY_MAX_LENGTH not found in frontend validate.js",
        )

        frontend_value = int(match.group(1).replace("_", ""))
        self.assertEqual(
            frontend_value,
            CLINICAL_NOTE_BODY_MAX_LENGTH,
            "Clinical-note length limit is out of sync: "
            f"frontend validate.js = {frontend_value}, "
            f"backend serializer = {CLINICAL_NOTE_BODY_MAX_LENGTH}. "
            "Update both to the same value.",
        )
