"""Guard tests for the public ``portal.stats`` and ``portal.awareness`` views.

These two endpoints were cleaned up to remove fabricated/inflated public
figures:

  * ``stats.total_registered_donors`` no longer carries a baseline offset on
    top of the real consented-donor count.
  * ``stats`` no longer emits a bare ``lives_saved_per_donor`` constant.
  * ``awareness`` per-organ ``waitlist_pct`` is computed live from
    ``WaitingListEntry.organ_needed`` instead of hardcoded percentages.
  * ``awareness.lives_saved_per_donor`` is an external (WHO) estimate and is
    only returned alongside its ``*_source_en/_ar`` attribution.
  * The awareness transplant counter is named ``transplants_performed`` — not a
    year-specific label like ``transplants_2024``.

The endpoints have no other test coverage, so these assertions pin the
contract and prevent a future change from silently re-introducing padded or
misleading public numbers.
"""

import re
from datetime import date

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Hospital
from apps.coordination.models import Donor, Match, WaitingListEntry
from apps.patients.models import Patient
from apps.portal.models import DonorRegistration

# Use a real but local cache so these tests don't depend on Redis being up and
# can't be contaminated by the 60s ``portal:stats`` cache or the 15-min
# ``cache_page`` wrapper on ``awareness``. Each test clears it in ``setUp``.
LOCMEM_CACHE = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
}

NO_THROTTLE = {
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {},
}


_ctr = [0]


def make_hospital(authorized=True, governorate="Amman"):
    _ctr[0] += 1
    return Hospital.objects.create(
        name_en=f"Test Hospital {_ctr[0]}",
        name_ar="مستشفى تجريبي",
        governorate=governorate,
        is_transplant_authorized=authorized,
    )


def make_patient(hospital):
    _ctr[0] += 1
    return Patient.objects.create(
        national_id=f"TST{_ctr[0]:010d}",
        full_name_en="Test Patient",
        full_name_ar="مريض تجريبي",
        dob=date(1990, 1, 1),
        blood_type="O+",
        sex="M",
        governorate="Amman",
        hospital=hospital,
    )


def make_waiting_entry(hospital, organ_needed):
    return WaitingListEntry.objects.create(
        recipient_patient=make_patient(hospital),
        organ_needed=organ_needed,
        hospital=hospital,
    )


def make_consented_registration():
    """A donor registration that counts toward ``total_registered_donors``:
    verified AND linked to a coordination donor whose status is ``consented``."""
    _ctr[0] += 1
    donor = Donor.objects.create(kind="pre_registered", status="consented")
    return DonorRegistration.objects.create(
        national_id=f"REG{_ctr[0]:010d}",
        full_name="Consented Donor",
        email=f"donor{_ctr[0]}@example.com",
        is_verified=True,
        coordination_donor=donor,
    )


@override_settings(CACHES=LOCMEM_CACHE, REST_FRAMEWORK=NO_THROTTLE)
class PublicStatsTest(TestCase):
    """``GET /api/v1/portal/stats`` — aggregate public counters only."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def _get(self):
        resp = self.client.get("/api/v1/portal/stats")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        return resp.data

    def test_total_registered_donors_is_zero_with_no_consented_donors(self):
        # With nothing in the database the count must be a true zero — no
        # fabricated baseline offset padding the public figure.
        data = self._get()
        self.assertEqual(data["total_registered_donors"], 0)

    def test_total_registered_donors_equals_real_consented_count(self):
        # 3 genuinely consented registrations …
        for _ in range(3):
            make_consented_registration()

        # … plus noise that must NOT be counted:
        #   verified but not consented,
        unconsented_donor = Donor.objects.create(kind="pre_registered", status="pending")
        DonorRegistration.objects.create(
            national_id="REGNOTCONSENT1",
            full_name="Pending Donor",
            email="pending@example.com",
            is_verified=True,
            coordination_donor=unconsented_donor,
        )
        #   and unverified with no coordination donor.
        DonorRegistration.objects.create(
            national_id="REGUNVERIFIED1",
            full_name="Unverified Donor",
            email="unverified@example.com",
            is_verified=False,
        )

        data = self._get()
        # Exactly the real consented count — no offset added on top.
        self.assertEqual(data["total_registered_donors"], 3)

    def test_stats_never_returns_bare_lives_saved_per_donor(self):
        # The unsourced lives-per-donor constant must not live on the stats
        # endpoint at all (it belongs only on awareness, with attribution).
        data = self._get()
        self.assertNotIn("lives_saved_per_donor", data)


@override_settings(CACHES=LOCMEM_CACHE, REST_FRAMEWORK=NO_THROTTLE)
class PublicAwarenessTest(TestCase):
    """``GET /api/v1/portal/awareness`` — public educational content."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.hospital = make_hospital()

    def _get(self):
        resp = self.client.get("/api/v1/portal/awareness")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        return resp.data

    def _organs_by_key(self, data):
        return {o["key"]: o for o in data["organs"]}

    def test_waitlist_pct_computed_from_real_data(self):
        # 3 kidney + 1 liver entries → kidney 75%, liver 25%.
        for _ in range(3):
            make_waiting_entry(self.hospital, "kidney")
        make_waiting_entry(self.hospital, "liver")

        organs = self._organs_by_key(self._get())
        self.assertEqual(organs["kidney"]["waitlist_pct"], 75)
        self.assertEqual(organs["liver"]["waitlist_pct"], 25)

    def test_waitlist_pct_is_zero_when_no_entries(self):
        # No hardcoded percentages — an empty waiting list yields 0 per organ.
        organs = self._organs_by_key(self._get())
        self.assertEqual(organs["kidney"]["waitlist_pct"], 0)
        self.assertEqual(organs["liver"]["waitlist_pct"], 0)

    def test_waitlist_pct_tracks_changing_data(self):
        # All-liver waiting list → liver 100%, kidney 0%.
        for _ in range(2):
            make_waiting_entry(self.hospital, "liver")
        organs = self._organs_by_key(self._get())
        self.assertEqual(organs["liver"]["waitlist_pct"], 100)
        self.assertEqual(organs["kidney"]["waitlist_pct"], 0)

    def test_lives_saved_per_donor_only_with_source_attribution(self):
        stats = self._get()["statistics"]
        # If the external estimate is present, both source attributions must
        # accompany it so the frontend can label it as an external figure.
        if "lives_saved_per_donor" in stats:
            self.assertIn("lives_saved_per_donor_source_en", stats)
            self.assertIn("lives_saved_per_donor_source_ar", stats)
            self.assertTrue(stats["lives_saved_per_donor_source_en"])
            self.assertTrue(stats["lives_saved_per_donor_source_ar"])

    def test_transplants_field_is_not_year_specific(self):
        stats = self._get()["statistics"]
        # The transplant counter must use the year-agnostic name …
        self.assertIn("transplants_performed", stats)
        # … and no statistic key may embed a hardcoded calendar year.
        for key in stats:
            self.assertIsNone(
                re.search(r"\b(19|20)\d{2}\b", key),
                f"statistic key '{key}' embeds a hardcoded year",
            )

    def test_transplants_performed_counts_only_connected_matches(self):
        patient = make_patient(self.hospital)
        entry = WaitingListEntry.objects.create(
            recipient_patient=patient, organ_needed="kidney", hospital=self.hospital
        )
        donor = Donor.objects.create(kind="deceased_brain", status="consented")
        # One completed (connected) transplant …
        Match.objects.create(
            donor=donor, waiting_list_entry=entry, organ="kidney", status="connected"
        )
        # … and one still in flight, which must not be counted.
        Match.objects.create(
            donor=donor, waiting_list_entry=entry, organ="kidney", status="proposed"
        )

        stats = self._get()["statistics"]
        self.assertEqual(stats["transplants_performed"], 1)
