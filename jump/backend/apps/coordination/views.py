from django.db import transaction
from django.utils import timezone
from rest_framework import generics, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.common.audit import record
from apps.common.models import AuditEntry
from apps.common.permissions import IsMoh
from apps.common.scoping import apply_moh_hospital_scope
from apps.notifications import notify
from apps.patients.models import Patient

from .models import (
    BrainDeathConfirmation,
    Donor,
    FamilyConsentPackage,
    LivingDonorApplication,
    LivingDonorProfile,
    Match,
    TransplantReadinessScore,
    WaitingListEntry,
)
from .serializers import (
    BrainDeathConfirmationSerializer,
    DonorSerializer,
    FamilyConsentPackageSerializer,
    LivingDonorApplicationSerializer,
    LivingDonorProfileSerializer,
    LivingDonorWorkupSerializer,
    MatchSerializer,
    ReadinessSerializer,
    WaitingListEntrySerializer,
)


_LIVING_DONOR_PROFILE_ALLOWED_ROLES = {
    "MOH", "DOCTOR", "LAB_TECH", "NURSE",
    "RADIOLOGIST", "HOSPITAL_COORDINATOR", "NEUROLOGIST",
}


class IsMohOrHospitalStaffForLivingDonorProfile(IsAuthenticated):
    """Only MoH or one of the six hospital-staff roles may touch
    LivingDonorProfile rows. Patients (and any unrecognised role) are
    rejected so the endpoint can never become a self-service form."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return getattr(request.user, "role", None) in _LIVING_DONOR_PROFILE_ALLOWED_ROLES


class LivingDonorProfileViewSet(viewsets.ModelViewSet):
    """Round-4 quick-register form for a living donor (separate from the
    multi-step LivingDonorApplication workflow). MoH sees all; hospital
    staff only see profiles registered at their own hospital."""

    serializer_class = LivingDonorProfileSerializer
    permission_classes = [IsMohOrHospitalStaffForLivingDonorProfile]

    def get_queryset(self):
        user = self.request.user
        qs = LivingDonorProfile.objects.select_related(
            "patient", "hospital", "registered_by"
        ).all()
        if getattr(user, "role", None) == "MOH":
            return qs
        if getattr(user, "hospital_id", None):
            return qs.filter(hospital=user.hospital)
        return qs.none()

    def perform_create(self, serializer):
        user = self.request.user
        patient = serializer.validated_data.get("patient")

        # Hospital scoping: a non-MoH user may only register a profile for a
        # patient that belongs to their own hospital. This prevents one
        # hospital from creating donor records against another hospital's
        # patient roster (cross-hospital IDOR).
        if user.role != "MOH":
            if not getattr(user, "hospital_id", None):
                raise PermissionDenied("Your account is not assigned to a hospital.")
            if patient is None or patient.hospital_id != user.hospital_id:
                raise PermissionDenied(
                    "You can only register living-donor profiles for patients at your own hospital."
                )
            hospital = user.hospital
            # Non-MoH callers can never create an already-approved/rejected row;
            # the MoH-only gate in perform_update must be the only path that
            # advances status. Always force the safe default on create.
            status_value = "pending"
        else:
            hospital = (
                getattr(user, "hospital", None)
                or (patient.hospital if patient else None)
            )
            status_value = serializer.validated_data.get("status", "pending")

        with transaction.atomic():
            obj = serializer.save(
                hospital=hospital, registered_by=user, status=status_value,
            )
            record(self.request, "living_donor_profile.create", "LivingDonorProfile", obj.id)
        # Notify the Ministry of Health that a living-donor profile awaits
        # review. A freshly registered profile is "pending" == awaiting MoH.
        try:
            recipients = notify.moh_assigned_to(hospital) or notify.all_moh()
            notify.send_to_many(
                "donor_case_submitted_to_moh", recipients,
                case_id=obj.id, case_type="living_donor_profile",
                sender_user=user,
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "living-donor profile create notify failed id=%s", obj.id,
            )

    def perform_update(self, serializer):
        # Re-validate hospital scoping for the patient FK on every update,
        # mirroring the check in perform_create.  Without this a hospital-staff
        # user could PATCH `patient` to a patient from another hospital and
        # permanently relink the profile while continuing to read that patient's
        # full details through the nested patient_detail response field.
        user = self.request.user
        if user.role != "MOH":
            new_patient_id = self.request.data.get("patient")
            if new_patient_id is not None:
                if not getattr(user, "hospital_id", None):
                    raise PermissionDenied("Your account is not assigned to a hospital.")
                if not _scoped_patient(user, new_patient_id):
                    raise PermissionDenied(
                        "You can only link living-donor profiles to patients at your own hospital."
                    )

        new_status = self.request.data.get("status")
        before_status = serializer.instance.status
        if new_status in ("approved", "rejected") and self.request.user.role != "MOH":
            raise PermissionDenied(
                "Only the Ministry of Health can approve or reject a living-donor profile."
            )
        with transaction.atomic():
            obj = serializer.save()
            record(self.request, "living_donor_profile.update", "LivingDonorProfile", obj.id)
        # When MoH decides, notify the registering hospital. Best-effort.
        try:
            if before_status != obj.status and obj.status in ("approved", "rejected"):
                event = (
                    "donor_moh_approved" if obj.status == "approved"
                    else "donor_moh_rejected"
                )
                recipients = (
                    ([obj.registered_by] if obj.registered_by_id else [])
                    + notify.role_at(obj.hospital, "HOSPITAL_COORDINATOR")
                )
                notify.send_to_many(
                    event, recipients,
                    case_id=obj.id, case_type="living_donor_profile",
                    sender_user=self.request.user,
                )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "living-donor profile decision notify failed id=%s", obj.id,
            )

    @action(detail=True, methods=["get"])
    def timeline(self, request, pk=None):
        """Per-living-donor timeline of actions, derived from the audit log.

        ``get_object`` enforces the same hospital scoping as the list view, so
        a hospital-staff user can only read the timeline of a profile at their
        own hospital.
        """
        obj = self.get_object()
        entries = AuditEntry.objects.filter(
            entity_type="LivingDonorProfile", entity_id=str(obj.id),
        ).select_related("actor_user").order_by("occurred_at")
        events = [
            {
                "id": e.id,
                "action": e.action,
                "label": _LIVING_DONOR_TIMELINE_LABELS.get(e.action, e.action),
                "actor_name": getattr(e.actor_user, "full_name", "") or "System",
                "occurred_at": e.occurred_at,
                "after": e.after or {},
            }
            for e in entries
        ]
        return Response(events)


_LIVING_DONOR_TIMELINE_LABELS = {
    "living_donor_profile.create": "Living-donor profile registered",
    "living_donor_profile.update": "Profile updated",
}


class IsMohOrHospitalStaff(IsAuthenticated):
    """MoH or any of the 5 hospital-staff roles can read coordination data."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        from apps.accounts.models import HOSPITAL_STAFF_ROLES
        role = getattr(request.user, "role", None)
        return role == "MOH" or role in HOSPITAL_STAFF_ROLES


CONSENT_TEMPLATE_AR = """\
حضرة عائلة المتبرع المحترمة،

نتقدم إليكم بأعمق مشاعر التعازي. وفقاً للتقييم الطبي، فإن قريبكم في حالة وفاة دماغية لا رجعة فيها. نطلب منكم النظر في تكريم إرثه عبر التبرع بالأعضاء، وهو فعل خير قد ينقذ حياة حتى ثمانية أشخاص.

التوجيه الديني:
• فتوى دار الإفتاء الأردنية: التبرع بالأعضاء جائز شرعاً ويُعدّ صدقة جارية.

الوعد بالكرامة:
• تتم جميع الإجراءات بأقصى درجات الاحترام والخصوصية.
• لن يتأثر مظهر جسد قريبكم في مراسم العزاء.
• تتحمل وزارة الصحة جميع التكاليف.

منسّق وزارة الصحة المختص متاح على مدار الساعة لمرافقتكم.
"""

CONSENT_TEMPLATE_EN = """\
To the family of the donor,

Please accept our deepest condolences. Based on a thorough medical assessment, your relative is in a state of irreversible brain death. We ask you to consider honouring their legacy through organ donation — an act of charity that may save up to eight lives.

Religious guidance:
• Jordanian Iftaa Department fatwa: organ donation is permissible and considered an ongoing charity (sadaqa jariya).

Dignity assurance:
• All procedures are conducted with the utmost respect and privacy.
• Your relative's appearance at funeral rites will not be affected.
• The Ministry of Health covers all associated costs.

A dedicated MoH coordinator is available around the clock to accompany you.
"""

FATWA_REFS = [
    {"authority": "Jordanian Iftaa Department", "ruling": "permitted"},
    {"authority": "Al-Azhar Sharia Council", "ruling": "permitted"},
]


def _hospital_donor_queryset(user):
    if user.role == "MOH":
        return Donor.objects.all()
    if user.hospital_id:
        return Donor.objects.filter(registering_hospital=user.hospital)
    return Donor.objects.none()


def _hospital_match_queryset(user):
    if user.role == "MOH":
        return Match.objects.all()
    if user.hospital_id:
        return Match.objects.filter(
            donor__registering_hospital=user.hospital
        ) | Match.objects.filter(
            waiting_list_entry__hospital=user.hospital
        )
    return Match.objects.none()


def _scoped_patient(user, patient_id):
    qs = Patient.objects.filter(id=patient_id)
    if user.role != "MOH":
        if not user.hospital_id:
            return None
        qs = qs.filter(hospital=user.hospital)
    return qs.first()


class DonorViewSet(viewsets.ModelViewSet):
    serializer_class = DonorSerializer
    permission_classes = [IsMohOrHospitalStaff]

    def get_queryset(self):
        qs = _hospital_donor_queryset(self.request.user)
        qs = apply_moh_hospital_scope(qs, self.request, "registering_hospital")
        review = self.request.query_params.get("moh_review_status")
        if review:
            qs = qs.filter(moh_review_status=review)
        return qs

    def _assert_donor_ownership(self, donor):
        user = self.request.user
        if user.role == "MOH":
            return
        if donor.registering_hospital_id != user.hospital_id:
            raise PermissionDenied("You do not have permission to modify this donor record.")

    def _validate_patient_id(self, patient_id):
        if not patient_id:
            return
        user = self.request.user
        if user.role == "MOH":
            return
        qs = Patient.objects.filter(id=patient_id)
        if user.hospital_id:
            qs = qs.filter(hospital=user.hospital)
        else:
            qs = Patient.objects.none()
        if not qs.exists():
            raise ValidationError({"patient_id": "Patient not found or does not belong to your hospital."})

    def perform_create(self, serializer):
        user = self.request.user
        hospital = user.hospital if user.is_authenticated else None
        patient_id = self.request.data.get("patient_id")
        self._validate_patient_id(patient_id)
        with transaction.atomic():
            donor = serializer.save(
                attending_user=user if user.is_authenticated else None,
                registering_hospital=hospital,
                moh_review_status="awaiting_moh",
            )
            record(self.request, "donor.create", "Donor", donor.id, after=DonorSerializer(donor).data)
        # Notify the Ministry of Health that a new donor awaits review. Failures
        # are logged but never block the registration response.
        try:
            recipients = notify.moh_assigned_to(hospital) or notify.all_moh()
            notify.send_to_many(
                "donor_case_submitted_to_moh", recipients,
                case_id=donor.id, case_type="deceased_donor",
                sender_user=user if user.is_authenticated else None,
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "donor create notify failed donor=%s", donor.id,
            )

    def update(self, request, *args, **kwargs):
        donor = self.get_object()
        self._assert_donor_ownership(donor)
        patient_id = request.data.get("patient_id")
        self._validate_patient_id(patient_id)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        donor = self.get_object()
        self._assert_donor_ownership(donor)
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsMoh])
    def approve(self, request, pk=None):  # pylint: disable=unused-argument
        return self._moh_decision(
            request, "moh_approved", "donor.moh_approve", "donor_moh_approved",
        )

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsMoh])
    def reject(self, request, pk=None):  # pylint: disable=unused-argument
        return self._moh_decision(
            request, "moh_rejected", "donor.moh_reject", "donor_moh_rejected",
        )

    def _moh_decision(self, request, new_status, audit_action, event):
        """Shared MoH approve/reject path for a registered donor. Only MoH may
        reach this (enforced by the action permission_classes)."""
        donor = self.get_object()
        note = (request.data.get("moh_decision_note") or "")[:1000]
        # Idempotent: repeating the same decision is a no-op (no metadata
        # rewrite, no re-notification).
        if donor.moh_review_status == new_status:
            return Response(DonorSerializer(donor).data)
        # A donor may only be decided once, while it is awaiting review. Once
        # approved or rejected the decision is final and cannot be flipped.
        if donor.moh_review_status != "awaiting_moh":
            return Response(
                {"detail": "This donor has already been reviewed by MoH."},
                status=status.HTTP_409_CONFLICT,
            )
        with transaction.atomic():
            before = DonorSerializer(donor).data
            donor.moh_review_status = new_status
            donor.moh_decision_by = request.user
            donor.moh_decision_at = timezone.now()
            donor.moh_decision_note = note
            donor.save(update_fields=[
                "moh_review_status", "moh_decision_by",
                "moh_decision_at", "moh_decision_note",
            ])
            record(
                request, audit_action, "Donor", donor.id,
                before=before, after=DonorSerializer(donor).data,
            )
        # Notify the registering hospital of the MoH decision.
        try:
            hosp = donor.registering_hospital
            recipients = (
                notify.role_at(hosp, "HOSPITAL_COORDINATOR")
                + notify.doctors_at(hosp)
                + ([donor.attending_user] if donor.attending_user_id else [])
            )
            notify.send_to_many(
                event, recipients,
                case_id=donor.id, case_type="deceased_donor",
                sender_user=request.user,
                extra_context={"reason": note} if note else None,
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "donor decision notify failed donor=%s", donor.id,
            )
        return Response(DonorSerializer(donor).data)


class WaitingListView(generics.ListAPIView):
    serializer_class = WaitingListEntrySerializer
    permission_classes = [IsMohOrHospitalStaff]

    def get_queryset(self):
        user = self.request.user
        if user.role == "MOH":
            qs = WaitingListEntry.objects.all()
        elif user.hospital_id:
            qs = WaitingListEntry.objects.filter(hospital=user.hospital)
        else:
            return WaitingListEntry.objects.none()

        qs = apply_moh_hospital_scope(qs, self.request, "hospital")

        organ = self.request.query_params.get("organ")
        urgency = self.request.query_params.get("urgency")
        if organ:
            qs = qs.filter(organ_needed=organ)
        if urgency:
            qs = qs.filter(urgency=urgency)
        urgency_rank = {"critical": 0, "urgent": 1, "routine": 2}
        return sorted(qs, key=lambda e: (urgency_rank.get(e.urgency, 3), e.listed_at))


class MatchViewSet(viewsets.ModelViewSet):
    serializer_class = MatchSerializer
    permission_classes = [IsMohOrHospitalStaff]

    def get_queryset(self):
        qs = _hospital_match_queryset(self.request.user)
        st = self.request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        return qs

    def _assert_moh(self):
        if self.request.user.role != "MOH":
            raise PermissionDenied("Only MoH users may modify match records.")

    def create(self, request, *args, **kwargs):
        self._assert_moh()
        response = super().create(request, *args, **kwargs)
        # Notify donor- and recipient-hospital coordinators that MoH has
        # proposed a new match.
        try:
            match_id = response.data.get("id") if hasattr(response, "data") else None
            if match_id:
                m = Match.objects.select_related(
                    "donor__registering_hospital",
                    "waiting_list_entry__hospital",
                ).filter(id=match_id).first()
                if m:
                    donor_h = m.donor.registering_hospital if m.donor else None
                    recip_h = m.waiting_list_entry.hospital if m.waiting_list_entry else None
                    recipients = (
                        notify.role_at(donor_h, "HOSPITAL_COORDINATOR")
                        + notify.doctors_at(donor_h)
                        + notify.role_at(recip_h, "HOSPITAL_COORDINATOR")
                        + notify.doctors_at(recip_h)
                    )
                    notify.send_to_many(
                        "match_proposed_by_moh", recipients,
                        case_id=match_id, case_type="match", sender_user=request.user,
                    )
        except Exception:
            pass
        return response

    def _maybe_notify_status_change(self, before_status, match):
        if before_status == match.status:
            return
        donor_h = match.donor.registering_hospital if match.donor else None
        recip_h = match.waiting_list_entry.hospital if match.waiting_list_entry else None
        if match.status == "cancelled":
            recipients = (
                notify.doctors_at(donor_h)
                + notify.role_at(donor_h, "HOSPITAL_COORDINATOR")
                + notify.doctors_at(recip_h)
                + notify.role_at(recip_h, "HOSPITAL_COORDINATOR")
            )
            notify.send_to_many(
                "harvest_rejected", recipients,
                case_id=match.id, case_type="match",
                sender_user=self.request.user,
            )

    def update(self, request, *args, **kwargs):
        self._assert_moh()
        before = self.get_object().status
        response = super().update(request, *args, **kwargs)
        try:
            m = Match.objects.filter(id=kwargs.get("pk") or self.kwargs.get("pk")).first()
            if m:
                self._maybe_notify_status_change(before, m)
        except Exception:
            pass
        return response

    def partial_update(self, request, *args, **kwargs):
        self._assert_moh()
        before = self.get_object().status
        response = super().partial_update(request, *args, **kwargs)
        try:
            m = Match.objects.filter(id=kwargs.get("pk") or self.kwargs.get("pk")).first()
            if m:
                self._maybe_notify_status_change(before, m)
        except Exception:
            pass
        return response

    def destroy(self, request, *args, **kwargs):
        self._assert_moh()
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsMoh])
    def approve(self, request, pk=None):  # pylint: disable=unused-argument
        match = self.get_object()
        with transaction.atomic():
            before = MatchSerializer(match).data
            match.status = "approved"
            match.approved_by_moh = request.user
            match.save()
            record(request, "match.approve", "Match", match.id, before=before, after=MatchSerializer(match).data)
        # Notify both hospitals' surgeons + coordinators that the harvest is
        # cleared to proceed.
        try:
            donor_h = match.donor.registering_hospital if match.donor else None
            recip_h = match.waiting_list_entry.hospital if match.waiting_list_entry else None
            recipients = (
                notify.doctors_at(donor_h)
                + notify.role_at(donor_h, "HOSPITAL_COORDINATOR")
                + notify.doctors_at(recip_h)
                + notify.role_at(recip_h, "HOSPITAL_COORDINATOR")
            )
            notify.send_to_many(
                "harvest_approved", recipients,
                case_id=match.id, case_type="match", sender_user=request.user,
            )
        except Exception:
            pass
        return Response(MatchSerializer(match).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsMoh])
    def connect(self, request, pk=None):  # pylint: disable=unused-argument
        match = self.get_object()
        with transaction.atomic():
            before = MatchSerializer(match).data
            match.status = "connected"
            match.save()
            record(request, "match.connect", "Match", match.id, before=before, after=MatchSerializer(match).data)
        return Response(MatchSerializer(match).data)


@api_view(["POST"])
@permission_classes([IsMohOrHospitalStaff])
def generate_family_consent(request):
    donor_id = request.data.get("donor_id")
    if not donor_id:
        return Response({"detail": "donor_id required"}, status=400)
    donor = _hospital_donor_queryset(request.user).filter(id=donor_id).first()
    if not donor:
        return Response({"detail": "donor not found"}, status=404)
    pkg_text = CONSENT_TEMPLATE_AR + "\n\n---\n\n" + CONSENT_TEMPLATE_EN
    with transaction.atomic():
        pkg = FamilyConsentPackage.objects.create(
            donor=donor, package_text=pkg_text, fatwa_refs=FATWA_REFS
        )
        record(request, "family_consent.generate", "FamilyConsentPackage", pkg.id)
    # Notify the hospital coordinator at the donor's hospital that the
    # consent package is ready for the family meeting.
    try:
        recipients = notify.role_at(donor.registering_hospital, "HOSPITAL_COORDINATOR")
        notify.send_to_many(
            "family_consent_package_ready", recipients,
            case_id=donor.id, case_type="donor", sender_user=request.user,
        )
    except Exception:
        pass
    return Response(FamilyConsentPackageSerializer(pkg).data, status=201)


@api_view(["GET"])
@permission_classes([IsMohOrHospitalStaff])
def readiness_for_match(request, match_id):
    match = _hospital_match_queryset(request.user).filter(id=match_id).first()
    if not match:
        return Response({"detail": "match not found"}, status=404)
    score, _ = TransplantReadinessScore.objects.get_or_create(
        match=match,
        defaults={
            "blood_supply_ok": True,
            "icu_bed_ok": True,
            "surgical_team_ok": True,
            "recipient_prepped_ok": False,
        },
    )
    return Response(ReadinessSerializer(score).data)


# ──────────────────────────────────────────────────────────────────────────
#  Round 2: brain-death confirmation endpoints
# ──────────────────────────────────────────────────────────────────────────


class BrainDeathConfirmationViewSet(viewsets.ModelViewSet):
    """POST creates a confirmation for a patient. PATCH updates by id.

    GET-by-patient is exposed via ``BrainDeathByPatientView`` because the
    spec wants ``/brain-death/{patient_id}/`` for retrieval but ``/{id}/``
    for updates.
    """

    serializer_class = BrainDeathConfirmationSerializer
    permission_classes = [IsMohOrHospitalStaff]
    http_method_names = ["post", "patch", "get", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        qs = BrainDeathConfirmation.objects.select_related(
            "patient", "certifying_hospital",
            "confirmed_by_neurologist_1", "confirmed_by_neurologist_2",
        )
        if user.role == "MOH":
            return qs
        if user.hospital_id:
            return qs.filter(patient__hospital=user.hospital)
        return qs.none()

    def _scope_patient_or_403(self, patient_id):
        patient = _scoped_patient(self.request.user, patient_id)
        if not patient:
            raise PermissionDenied("Patient not found or not in your hospital.")
        return patient

    def perform_create(self, serializer):
        # Round 3: only clinical roles may create a brain-death record.
        WRITE_ROLES = {"DOCTOR", "HOSPITAL_COORDINATOR", "NEUROLOGIST", "MOH"}
        if self.request.user.role not in WRITE_ROLES:
            raise PermissionDenied(
                "Only doctors, coordinators, neurologists or MoH may create brain-death records."
            )
        patient_id = self.request.data.get("patient")
        patient = self._scope_patient_or_403(patient_id)
        with transaction.atomic():
            bd = serializer.save(certifying_hospital=patient.hospital)
            self._maybe_advance_donor_status(bd)
            record(self.request, "brain_death.create", "BrainDeathConfirmation", bd.id)

    def perform_update(self, serializer):
        # Round 3: enforce the assessment lock. If the patient's
        # brain_death_assessment_locked flag is true, only the two assigned
        # neurologists may PATCH the record. If unlocked, only the clinical
        # roles that own this workflow may write — nurses and lab techs may
        # read but never edit a brain-death record.
        original = serializer.instance
        patient = original.patient
        user = self.request.user
        WRITE_ROLES = {"DOCTOR", "HOSPITAL_COORDINATOR", "NEUROLOGIST", "MOH"}
        if user.role not in WRITE_ROLES:
            raise PermissionDenied(
                "Only doctors, coordinators, neurologists or MoH may modify brain-death records."
            )
        if patient.brain_death_assessment_locked:
            allowed_ids = {
                patient.assigned_neurologist_1_id,
                patient.assigned_neurologist_2_id,
            }
            if user.id not in allowed_ids and user.role != "MOH":
                raise PermissionDenied(
                    "This brain-death assessment is locked to the two assigned neurologists."
                )

        validated = serializer.validated_data
        if "patient" in validated and validated["patient"].pk != original.patient_id:
            raise PermissionDenied("Cannot reassign a brain-death record to a different patient.")
        if "certifying_hospital" in validated and validated["certifying_hospital"].pk != original.certifying_hospital_id:
            raise PermissionDenied("Cannot reassign a brain-death record to a different hospital.")

        with transaction.atomic():
            bd = serializer.save()
            self._maybe_advance_donor_status(bd)
            record(self.request, "brain_death.update", "BrainDeathConfirmation", bd.id)

    @staticmethod
    def _maybe_advance_donor_status(bd):
        """Auto-advance the patient's donor_status when the checklist completes.

        Round 3: also clears the assessment lock and notifies the
        coordinator + originally-requesting doctor that the verdict is in.
        """
        if bd.is_complete and bd.patient.donor_status not in (
            "brain_death_confirmed", "family_approached", "family_consented",
            "organs_assessed", "submitted_to_moh", "moh_approved",
            "harvest_in_progress", "organs_procured", "case_closed",
        ):
            bd.patient.donor_status = "brain_death_confirmed"
            bd.patient.brain_death_assessment_locked = False
            bd.patient.save(update_fields=["donor_status", "brain_death_assessment_locked"])
            try:
                hospital = bd.patient.hospital
                recipients = (
                    notify.role_at(hospital, "HOSPITAL_COORDINATOR")
                    + notify.doctors_at(hospital)
                )
                if bd.patient.assigned_neurologist_1_id:
                    recipients.append(bd.patient.assigned_neurologist_1)
                if bd.patient.assigned_neurologist_2_id:
                    recipients.append(bd.patient.assigned_neurologist_2)
                notify.send_to_many(
                    "donor_case_submitted_to_moh", recipients,
                    case_id=bd.patient_id, case_type="patient",
                    extra_context={"event": "brain_death_confirmed"},
                )
            except Exception:
                pass


@api_view(["POST"])
@permission_classes([IsMohOrHospitalStaff])
def assign_neurologists(request):
    """POST /api/v1/coordination/brain-death/assign-neurologists/

    Body: ``{"patient_id": <int>, "neurologist_1_id": <int>, "neurologist_2_id": <int>}``

    Locks the patient's brain-death assessment to the two neurologists. Only
    DOCTOR / HOSPITAL_COORDINATOR (or MoH) may call this. Both users must
    have role NEUROLOGIST and (when the caller is hospital staff) belong to
    the caller's hospital.
    """
    user = request.user
    if user.role not in ("DOCTOR", "HOSPITAL_COORDINATOR", "MOH"):
        raise PermissionDenied(
            "Only doctors or hospital coordinators may assign neurologists."
        )

    pid = request.data.get("patient_id")
    n1_id = request.data.get("neurologist_1_id")
    n2_id = request.data.get("neurologist_2_id")
    if not (pid and n1_id and n2_id):
        raise ValidationError({
            "detail": "patient_id, neurologist_1_id and neurologist_2_id are required.",
        })
    if int(n1_id) == int(n2_id):
        raise ValidationError({"detail": "Two distinct neurologists are required."})

    patient = _scoped_patient(user, pid)
    if not patient:
        raise PermissionDenied("Patient not found or not in your hospital.")

    from apps.accounts.models import User
    n_qs = User.objects.filter(id__in=[n1_id, n2_id], role="NEUROLOGIST", is_active=True)
    if user.role != "MOH" and user.hospital_id:
        n_qs = n_qs.filter(hospital=user.hospital)
    found = {u.id: u for u in n_qs}
    if int(n1_id) not in found or int(n2_id) not in found:
        raise ValidationError({
            "detail": "One or both users are not active neurologists at this hospital.",
        })

    n1 = found[int(n1_id)]
    n2 = found[int(n2_id)]
    with transaction.atomic():
        patient.assigned_neurologist_1 = n1
        patient.assigned_neurologist_2 = n2
        patient.brain_death_assessment_locked = True
        patient.save(update_fields=[
            "assigned_neurologist_1", "assigned_neurologist_2",
            "brain_death_assessment_locked",
        ])

        # Make sure a (possibly empty) BrainDeathConfirmation exists so the
        # neurologists can immediately load and edit the record.
        BrainDeathConfirmation.objects.get_or_create(
            patient=patient,
            defaults={"certifying_hospital": patient.hospital},
        )

        record(request, "brain_death.assign_neurologists", "Patient", patient.id, after={
            "neurologist_1_id": n1.id,
            "neurologist_2_id": n2.id,
        })

    try:
        notify.send_to_many(
            "neurologist_assessment_requested",
            [n1, n2],
            case_id=patient.id, case_type="patient", sender_user=request.user,
            extra_context={"patient_name": patient.full_name_en},
        )
    except Exception:
        pass

    return Response({
        "patient_id": patient.id,
        "brain_death_assessment_locked": True,
        "assigned_neurologist_1_id": n1.id,
        "assigned_neurologist_1_name": n1.full_name,
        "assigned_neurologist_2_id": n2.id,
        "assigned_neurologist_2_name": n2.full_name,
    }, status=200)


class BrainDeathByPatientView(generics.RetrieveAPIView):
    """GET /api/v1/coordination/brain-death/{patient_id}/"""

    serializer_class = BrainDeathConfirmationSerializer
    permission_classes = [IsMohOrHospitalStaff]
    lookup_url_kwarg = "patient_id"

    def get_object(self):
        patient_id = self.kwargs["patient_id"]
        patient = _scoped_patient(self.request.user, patient_id)
        if not patient:
            from rest_framework.exceptions import NotFound
            raise NotFound("Patient not found or not in your hospital.")
        try:
            return BrainDeathConfirmation.objects.select_related(
                "patient", "certifying_hospital",
            ).get(patient=patient)
        except BrainDeathConfirmation.DoesNotExist as exc:
            from rest_framework.exceptions import NotFound
            raise NotFound("No brain-death confirmation exists for this patient.") from exc


# ──────────────────────────────────────────────────────────────────────────
#  Round 2: living donor application endpoints
# ──────────────────────────────────────────────────────────────────────────


class LivingDonorApplicationViewSet(viewsets.ModelViewSet):
    serializer_class = LivingDonorApplicationSerializer
    permission_classes = [IsMohOrHospitalStaff]

    def get_queryset(self):
        user = self.request.user
        qs = LivingDonorApplication.objects.select_related(
            "donor_patient", "intended_recipient",
            "submitted_by", "moh_decision_by",
        ).prefetch_related("workup_items")
        if user.role == "MOH":
            return qs
        if user.hospital_id:
            return qs.filter(donor_patient__hospital=user.hospital)
        return qs.none()

    def perform_create(self, serializer):
        donor_patient_id = self.request.data.get("donor_patient")
        if not _scoped_patient(self.request.user, donor_patient_id):
            raise ValidationError({
                "donor_patient": "Patient not found or not in your hospital."
            })
        # If an intended_recipient is supplied, scope-check it too.
        recipient_id = self.request.data.get("intended_recipient")
        if recipient_id and not _scoped_patient(self.request.user, recipient_id):
            raise ValidationError({
                "intended_recipient": "Recipient not found or not in your hospital."
            })
        with transaction.atomic():
            app = serializer.save(submitted_by=self.request.user)
            record(self.request, "living_donor.create", "LivingDonorApplication", app.id)

    def perform_update(self, serializer):
        # Re-validate hospital scoping for the two patient FK fields on every
        # update, mirroring the checks in perform_create.  Without this a
        # hospital-staff user could PATCH donor_patient or intended_recipient
        # to a patient from another hospital and read that patient's full
        # details through the nested *_detail response fields.
        user = self.request.user
        donor_patient_id = self.request.data.get("donor_patient")
        if donor_patient_id is not None:
            if not _scoped_patient(user, donor_patient_id):
                raise ValidationError({
                    "donor_patient": "Patient not found or not in your hospital."
                })
        recipient_id = self.request.data.get("intended_recipient")
        if recipient_id is not None:
            if not _scoped_patient(user, recipient_id):
                raise ValidationError({
                    "intended_recipient": "Recipient not found or not in your hospital."
                })

        # Only MoH may move an application into the moh_approved / moh_rejected
        # terminal states — those statuses must reflect a real ministry
        # decision, not a hospital-side write.
        new_status = self.request.data.get("status")
        before_status = serializer.instance.status
        extra = {}
        if new_status in ("moh_approved", "moh_rejected"):
            if self.request.user.role != "MOH":
                raise PermissionDenied(
                    "Only the Ministry of Health can approve or reject a living-donor application."
                )
            extra["moh_decision_by"] = self.request.user
        with transaction.atomic():
            app = serializer.save(**extra)
            record(self.request, "living_donor.update", "LivingDonorApplication", app.id)

        # Notify the right people whenever the lifecycle state crosses a
        # meaningful threshold. Surface failures to the log so silent
        # breakage is investigatable, but never block the API response.
        try:
            self._notify_status_change(before_status, app)
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "living-donor notify failed app=%s before=%s after=%s",
                app.id, before_status, app.status,
            )

    def _notify_status_change(self, before_status, app):
        if before_status == app.status:
            return
        hospital = app.donor_patient.hospital if app.donor_patient else None
        if app.status == "submitted_to_moh":
            recipients = notify.moh_assigned_to(hospital) or notify.all_moh()
            notify.send_to_many(
                "donor_case_submitted_to_moh", recipients,
                case_id=app.id, case_type="living_donor",
                sender_user=self.request.user,
            )
        elif app.status == "moh_approved":
            recipients = (
                ([app.submitted_by] if app.submitted_by_id else [])
                + notify.role_at(hospital, "HOSPITAL_COORDINATOR")
            )
            notify.send_to_many(
                "living_donor_moh_approved", recipients,
                case_id=app.id, case_type="living_donor",
                sender_user=self.request.user,
                extra_context={"jcotd": app.jcotd_approval_number or ""},
            )
        elif app.status == "moh_rejected":
            recipients = [app.submitted_by] if app.submitted_by_id else []
            notify.send_to_many(
                "living_donor_moh_rejected", recipients,
                case_id=app.id, case_type="living_donor",
                sender_user=self.request.user,
                extra_context={"reason": (app.moh_decision_note or "")[:200]},
            )

    @action(detail=True, methods=["get", "post"], url_path="workup")
    def workup(self, request, pk=None):  # pylint: disable=unused-argument
        app = self.get_object()
        if request.method == "GET":
            items = app.workup_items.all()
            return Response(LivingDonorWorkupSerializer(items, many=True).data)

        # POST — add a new workup item.
        data = dict(request.data)
        # normalize multipart-style single-element lists
        for k, v in list(data.items()):
            if isinstance(v, list) and len(v) == 1:
                data[k] = v[0]
        serializer = LivingDonorWorkupSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            item = serializer.save(application=app, performed_by=request.user)
            record(request, "living_donor.workup_add", "LivingDonorWorkup", item.id)
        return Response(LivingDonorWorkupSerializer(item).data, status=status.HTTP_201_CREATED)


# ──────────────────────────────────────────────────────────────────────────
#  Clinical allocation scoring (KDPI/EPTS for kidney, MELD-Na/PELD for liver)
#
#  Two organ families:
#    * Kidney → KAS  (KDPI + EPTS + HLA + CPRA, ABO-gated)
#    * Liver  → MELD-Na (adults) / PELD (paeds), Status 1A overrides
#
#  All four endpoints are MoH-only by design: allocation is a national
#  decision and hospital staff may not see ranked candidate lists from
#  other hospitals. The hospital-scoped waitlist sits on `WaitingListView`
#  above and is unchanged.
# ──────────────────────────────────────────────────────────────────────────

from .services import (  # noqa: E402  pylint: disable=wrong-import-position
    rank_kidney_recipients,
    rank_liver_recipients,
    compute_epts,
    compute_liver_priority,
)


def _get_donor_or_404(donor_id):
    """Resolve a Donor by id with the patient prefetched, or raise 404."""
    try:
        return (
            Donor.objects
            .select_related("patient", "registering_hospital")
            .get(pk=donor_id)
        )
    except Donor.DoesNotExist:
        return None


@api_view(["GET"])
@permission_classes([IsMoh])
def kidney_allocation_for_donor(request, donor_id):
    """
    GET /api/v1/coordination/allocation/kidney/<donor_id>/

    Returns the full KAS-style ranked candidate list for a deceased
    donor: KDPI breakdown for the donor, plus every kidney-waitlist
    candidate's EPTS, HLA mismatch, CPRA bonus, ABO compatibility and
    final pair score. Candidates are sorted by score descending.
    """
    donor = _get_donor_or_404(donor_id)
    if donor is None:
        return Response({"detail": "Donor not found."}, status=status.HTTP_404_NOT_FOUND)
    result = rank_kidney_recipients(donor)
    record(request, "allocation.kidney.rank", "Donor", donor.id)
    return Response(result)


@api_view(["GET"])
@permission_classes([IsMoh])
def liver_allocation_for_donor(request, donor_id):
    """
    GET /api/v1/coordination/allocation/liver/<donor_id>/

    Liver allocation: MELD-Na (or PELD for paediatric), Status 1A
    auto-tops, HCC exception points additive. ABO compatibility gates
    the list — incompatible candidates appear with score 0 and an
    explicit reason so reviewers can verify the system isn't silently
    filtering anyone out.
    """
    donor = _get_donor_or_404(donor_id)
    if donor is None:
        return Response({"detail": "Donor not found."}, status=status.HTTP_404_NOT_FOUND)
    result = rank_liver_recipients(donor)
    record(request, "allocation.liver.rank", "Donor", donor.id)
    return Response(result)


@api_view(["GET"])
@permission_classes([IsMoh])
def kidney_waitlist_ranked(request):
    """
    GET /api/v1/coordination/waitlist/kidney/

    Donor-independent kidney waitlist with EPTS computed for every
    candidate. Useful for the MoH's standing-list view before any
    specific donor enters the system. Sorted by urgency (critical
    first), then ascending EPTS (best expected survival first).
    """
    qs = (
        WaitingListEntry.objects
        .filter(organ_needed="kidney")
        .select_related("recipient_patient", "hospital")
    )
    items = []
    for wle in qs:
        rcp = wle.recipient_patient
        age = None
        if rcp and rcp.dob:
            today = timezone.now().date()
            age = today.year - rcp.dob.year - (
                (today.month, today.day) < (rcp.dob.month, rcp.dob.day)
            )
        epts = compute_epts(
            age=age,
            diabetes=wle.diabetes,
            prior_solid_organ_transplant=wle.prior_solid_organ_transplant,
            dialysis_start_date=wle.dialysis_start_date,
        )
        items.append({
            "waiting_list_entry_id": wle.id,
            "recipient_id": rcp.id if rcp else None,
            "recipient_name": rcp.full_name_en if rcp else "",
            "recipient_national_id": rcp.national_id if rcp else "",
            "recipient_blood_type": rcp.blood_type if rcp else "",
            "recipient_age": age,
            "hospital": wle.hospital.name_en if wle.hospital else "",
            "urgency": wle.urgency,
            "listed_at": wle.listed_at.isoformat() if wle.listed_at else None,
            "cpra": wle.cpra,
            "epts": {
                "epts": epts.epts,
                "raw": epts.raw,
                "years_on_dialysis": epts.years_on_dialysis,
                "components": epts.components,
                "missing_fields": epts.missing_fields,
            },
        })
    urgency_rank = {"critical": 0, "urgent": 1, "routine": 2}
    items.sort(key=lambda x: (
        urgency_rank.get(x["urgency"], 9),
        x["epts"]["epts"],
        x["waiting_list_entry_id"],
    ))
    return Response({"organ": "kidney", "candidates": items})


@api_view(["GET"])
@permission_classes([IsMoh])
def liver_waitlist_ranked(request):
    """
    GET /api/v1/coordination/waitlist/liver/

    Donor-independent liver waitlist sorted by MELD-Na / PELD
    (Status 1A first, then by score descending). ABO is not relevant
    here because no donor is specified.
    """
    qs = (
        WaitingListEntry.objects
        .filter(organ_needed="liver")
        .select_related("recipient_patient", "hospital")
    )
    items = []
    for wle in qs:
        rcp = wle.recipient_patient
        priority = compute_liver_priority(
            dob=rcp.dob if rcp else None,
            bilirubin=wle.lab_bilirubin,
            inr=wle.lab_inr,
            creatinine=wle.lab_creatinine,
            sodium=wle.lab_sodium,
            albumin=wle.lab_albumin,
            on_dialysis=wle.on_dialysis,
            status_1a=wle.liver_status_1a,
            hcc_exception_points=wle.liver_hcc_exception_points,
            abo_compatible=True,  # no donor → ABO not applicable
        )
        items.append({
            "waiting_list_entry_id": wle.id,
            "recipient_id": rcp.id if rcp else None,
            "recipient_name": rcp.full_name_en if rcp else "",
            "recipient_national_id": rcp.national_id if rcp else "",
            "recipient_blood_type": rcp.blood_type if rcp else "",
            "hospital": wle.hospital.name_en if wle.hospital else "",
            "urgency": wle.urgency,
            "listed_at": wle.listed_at.isoformat() if wle.listed_at else None,
            "labs_updated_at": (
                wle.labs_updated_at.isoformat() if wle.labs_updated_at else None
            ),
            "score": priority["score"],
            "priority": priority,
        })
    items.sort(key=lambda x: (-x["score"], x["waiting_list_entry_id"]))
    return Response({"organ": "liver", "candidates": items})
