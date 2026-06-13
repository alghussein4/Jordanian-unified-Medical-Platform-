from rest_framework import serializers

from apps.patients.serializers import PatientSerializer

from .models import (
    BrainDeathConfirmation,
    Donor,
    FamilyConsentPackage,
    LivingDonorApplication,
    LivingDonorProfile,
    LivingDonorWorkup,
    Match,
    TransplantReadinessScore,
    WaitingListEntry,
)


class DonorSerializer(serializers.ModelSerializer):
    patient = PatientSerializer(read_only=True)
    patient_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)
    registering_hospital = serializers.PrimaryKeyRelatedField(read_only=True)
    registering_hospital_name = serializers.CharField(source="registering_hospital.name_en", read_only=True)
    is_dcd = serializers.BooleanField(read_only=True)
    moh_review_status = serializers.CharField(read_only=True)
    moh_review_status_label = serializers.CharField(source="get_moh_review_status_display", read_only=True)
    moh_decision_note = serializers.CharField(read_only=True)
    moh_decision_by_name = serializers.CharField(source="moh_decision_by.full_name", read_only=True)
    moh_decision_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = Donor
        fields = (
            "id",
            "kind",
            "status",
            "patient",
            "patient_id",
            "organs_pledged",
            "registered_at",
            "registering_hospital",
            "registering_hospital_name",
            "moh_review_status",
            "moh_review_status_label",
            "moh_decision_note",
            "moh_decision_by_name",
            "moh_decision_at",
            "notes",
            # Donor identity (Issue 5 — collected at registration, not via patient)
            "full_name",
            "national_id",
            "dob",
            "sex",
            "blood_type",
            "nationality",
            # Allocation-scoring clinical fields (all optional)
            "donor_age",
            "donor_height_cm",
            "donor_weight_kg",
            "donor_ethnicity_african",
            "donor_hypertension",
            "donor_diabetes",
            "donor_cod_cva",
            "donor_serum_creatinine",
            "donor_hcv_positive",
            "donor_hla_profile",
            "is_dcd",
        )


class WaitingListEntrySerializer(serializers.ModelSerializer):
    recipient = PatientSerializer(source="recipient_patient", read_only=True)
    hospital_name = serializers.CharField(source="hospital.name_en", read_only=True)

    class Meta:
        model = WaitingListEntry
        fields = (
            "id",
            "recipient",
            "recipient_patient",
            "organ_needed",
            "urgency",
            "hla_profile",
            "listed_at",
            "hospital",
            "hospital_name",
            # Kidney scoring fields
            "cpra",
            "dialysis_start_date",
            "prior_solid_organ_transplant",
            "diabetes",
            # Liver scoring fields
            "lab_bilirubin",
            "lab_inr",
            "lab_creatinine",
            "lab_sodium",
            "lab_albumin",
            "on_dialysis",
            "liver_status_1a",
            "liver_hcc_exception_points",
            "labs_updated_at",
            # Common
            "height_cm",
            "weight_kg",
        )


class FamilyConsentPackageSerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyConsentPackage
        fields = ("id", "donor", "package_text", "fatwa_refs", "generated_at")


class ReadinessSerializer(serializers.ModelSerializer):
    score = serializers.IntegerField(read_only=True)

    class Meta:
        model = TransplantReadinessScore
        fields = (
            "id",
            "match",
            "blood_supply_ok",
            "icu_bed_ok",
            "surgical_team_ok",
            "recipient_prepped_ok",
            "computed_at",
            "score",
        )


class MatchSerializer(serializers.ModelSerializer):
    donor = DonorSerializer(read_only=True)
    waiting_list_entry = WaitingListEntrySerializer(read_only=True)
    readiness = ReadinessSerializer(read_only=True)

    class Meta:
        model = Match
        fields = (
            "id",
            "donor",
            "waiting_list_entry",
            "organ",
            "compatibility_score",
            "cold_ischemia_window_seconds",
            "time_remaining_seconds",
            "status",
            "created_at",
            "approved_by_moh",
            "readiness",
        )


# ──────────────────────────────────────────────────────────────────────────
#  Round 2: brain-death + living-donor serializers
# ──────────────────────────────────────────────────────────────────────────


class BrainDeathConfirmationSerializer(serializers.ModelSerializer):
    is_complete = serializers.BooleanField(read_only=True)
    patient_name = serializers.CharField(source="patient.full_name_en", read_only=True)
    patient_national_id = serializers.CharField(source="patient.national_id", read_only=True)
    neurologist_1_name = serializers.CharField(
        source="confirmed_by_neurologist_1.full_name", read_only=True
    )
    neurologist_2_name = serializers.CharField(
        source="confirmed_by_neurologist_2.full_name", read_only=True
    )
    certifying_hospital_name = serializers.CharField(
        source="certifying_hospital.name_en", read_only=True
    )

    class Meta:
        model = BrainDeathConfirmation
        fields = (
            "id",
            "patient",
            "patient_name",
            "patient_national_id",
            "confirmed_by_neurologist_1",
            "neurologist_1_name",
            "confirmed_at_1",
            "confirmed_by_neurologist_2",
            "neurologist_2_name",
            "confirmed_at_2",
            "apnea_test_result",
            "gcs_score",
            "time_of_declaration",
            "certifying_hospital",
            "certifying_hospital_name",
            "is_complete",
            "created_at",
            "updated_at",
        )

    def validate(self, attrs):
        instance = getattr(self, "instance", None)
        n1 = attrs.get("confirmed_by_neurologist_1",
                       getattr(instance, "confirmed_by_neurologist_1", None))
        n2 = attrs.get("confirmed_by_neurologist_2",
                       getattr(instance, "confirmed_by_neurologist_2", None))
        n1_id = getattr(n1, "id", n1)
        n2_id = getattr(n2, "id", n2)
        if n1_id and n2_id and n1_id == n2_id:
            raise serializers.ValidationError({
                "detail": "Two different neurologists are required — the same user cannot confirm both slots.",
            })
        return attrs


class LivingDonorWorkupSerializer(serializers.ModelSerializer):
    test_type_label = serializers.CharField(source="get_test_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    performed_by_name = serializers.CharField(
        source="performed_by.full_name", read_only=True
    )

    class Meta:
        model = LivingDonorWorkup
        fields = (
            "id",
            "application",
            "test_type",
            "test_type_label",
            "result_summary",
            "result_file",
            "performed_by",
            "performed_by_name",
            "performed_at",
            "status",
            "status_label",
        )
        read_only_fields = ("application",)


class LivingDonorApplicationSerializer(serializers.ModelSerializer):
    donor_patient_detail = PatientSerializer(source="donor_patient", read_only=True)
    intended_recipient_detail = PatientSerializer(source="intended_recipient", read_only=True)
    workup_items = LivingDonorWorkupSerializer(many=True, read_only=True)
    workup_total = serializers.SerializerMethodField()
    workup_completed = serializers.SerializerMethodField()
    submitted_by_name = serializers.CharField(
        source="submitted_by.full_name", read_only=True
    )
    moh_decision_by_name = serializers.CharField(
        source="moh_decision_by.full_name", read_only=True
    )
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = LivingDonorApplication
        fields = (
            "id",
            "donor_patient",
            "donor_patient_detail",
            "kind",
            "kind_label",
            "intended_recipient",
            "intended_recipient_detail",
            "intended_recipient_name",
            "relationship_to_recipient",
            "organs_offered",
            "status",
            "status_label",
            "submitted_by",
            "submitted_by_name",
            "moh_decision_by",
            "moh_decision_by_name",
            "moh_decision_note",
            "jcotd_approval_number",
            "workup_items",
            "workup_total",
            "workup_completed",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("submitted_by", "moh_decision_by")

    def get_workup_total(self, obj):
        return obj.workup_items.count()

    def get_workup_completed(self, obj):
        return obj.workup_items.filter(status="completed").count()

    def validate_organs_offered(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("organs_offered must be a list.")
        # Living donors can donate one kidney or a partial liver — never both kidneys.
        if "kidney_left" in value and "kidney_right" in value:
            raise serializers.ValidationError(
                "Living donors cannot offer both kidneys."
            )
        return value


class LivingDonorProfileSerializer(serializers.ModelSerializer):
    patient_detail = PatientSerializer(source="patient", read_only=True)
    organ_offered_label = serializers.CharField(source="get_organ_offered_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    hospital_name = serializers.CharField(source="hospital.name_en", read_only=True)
    registered_by_name = serializers.CharField(source="registered_by.full_name", read_only=True)

    class Meta:
        model = LivingDonorProfile
        fields = (
            "id",
            "patient",
            "patient_detail",
            "recipient_name",
            "recipient_relationship",
            "organ_offered",
            "organ_offered_label",
            "status",
            "status_label",
            "notes",
            "hospital",
            "hospital_name",
            "registered_by",
            "registered_by_name",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("hospital", "registered_by")
