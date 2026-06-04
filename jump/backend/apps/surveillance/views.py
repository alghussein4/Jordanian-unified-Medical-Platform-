from django.utils import timezone
from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from rest_framework.permissions import BasePermission

from apps.common.permissions import IsMoh
from apps.common.scoping import apply_moh_hospital_scope


class IsStaffOrMoh(BasePermission):
    """Hospital staff or Ministry of Health — explicitly excludes PATIENT.

    The Capacity page and blood-supply request are operational features, so
    they must never be reachable by authenticated patient accounts.
    """

    def has_permission(self, request, view):
        from apps.accounts.models import HOSPITAL_STAFF_ROLES
        u = request.user
        return bool(
            u and u.is_authenticated
            and (u.role == "MOH" or u.role in HOSPITAL_STAFF_ROLES)
        )

from .models import (
    Governorate,
    HospitalReadinessSnapshot,
    OrganUtilizationStat,
    WaitingListMortality,
    OutbreakAlert,
)
from .serializers import (
    GovernorateSerializer,
    HospitalReadinessSerializer,
    OrganUtilizationSerializer,
    WaitingListMortalitySerializer,
    OutbreakAlertSerializer,
)


# Surveillance is a national-oversight feature — only the Ministry of Health
# can read these endpoints. Hospital staff see their own data through the
# coordination + records APIs instead.
SURVEILLANCE_PERMS = [IsAuthenticated, IsMoh]


class HospitalReadinessListView(generics.ListAPIView):
    serializer_class = HospitalReadinessSerializer
    permission_classes = SURVEILLANCE_PERMS

    def get_queryset(self):
        # latest snapshot per hospital
        from django.db.models import Max
        latest_ids = (
            HospitalReadinessSnapshot.objects.values("hospital")
            .annotate(latest=Max("id"))
            .values_list("latest", flat=True)
        )
        qs = HospitalReadinessSnapshot.objects.filter(id__in=list(latest_ids))
        return apply_moh_hospital_scope(qs, self.request, "hospital")


class UtilizationListView(generics.ListAPIView):
    serializer_class = OrganUtilizationSerializer
    permission_classes = SURVEILLANCE_PERMS

    def get_queryset(self):
        period = self.request.query_params.get("period")
        qs = OrganUtilizationStat.objects.all()
        if period:
            qs = qs.filter(period_month=period)
        return qs


class MortalityListView(generics.ListAPIView):
    serializer_class = WaitingListMortalitySerializer
    permission_classes = SURVEILLANCE_PERMS

    def get_queryset(self):
        period = self.request.query_params.get("period")
        qs = WaitingListMortality.objects.all()
        if period:
            qs = qs.filter(period_month=period)
        return qs


class OutbreakListView(generics.ListAPIView):
    serializer_class = OutbreakAlertSerializer
    permission_classes = SURVEILLANCE_PERMS

    def get_queryset(self):
        active = self.request.query_params.get("active")
        qs = OutbreakAlert.objects.all()
        if active == "true":
            qs = qs.filter(ended_at__isnull=True)
        return qs


class GovernorateListView(generics.ListAPIView):
    queryset = Governorate.objects.all()
    serializer_class = GovernorateSerializer
    permission_classes = SURVEILLANCE_PERMS


# ──────────────────────────────────────────────────────────────────────────
#  Issue 10 — AI/rule-based forecasting suggestions for MoH coordinators
# ──────────────────────────────────────────────────────────────────────────

BLOOD_TYPES = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
ICU_BEDS_PER_HOSPITAL = 12  # assumed capacity baseline for the availability %


def _last_n_months(n):
    out = []
    today = timezone.now().date().replace(day=1)
    for i in range(n):
        y = today.year
        m = today.month - i
        while m <= 0:
            m += 12
            y -= 1
        out.append(f"{y:04d}-{m:02d}")
    return out


def _utilization_suggestions():
    """Flag organs whose acceptance (utilization) rate is critically low."""
    from apps.coordination.models import Match

    out = []
    recent = _last_n_months(3)
    for organ in ("kidney", "liver"):
        qs = Match.objects.filter(
            organ=organ, created_at__date__gte=_month_floor(recent[-1])
        )
        total = qs.count()
        if total < 5:
            continue  # too little signal to judge utilization
        used = qs.filter(status__in=["approved", "connected"]).count()
        rate = used / total
        if rate < 0.40:
            out.append({
                "category": "shortage",
                "severity": "critical",
                "message": (
                    f"{organ.capitalize()} utilization is critically low "
                    f"({rate * 100:.0f}% of proposed matches accepted in the last "
                    f"3 months)."
                ),
                "recommended_action": (
                    f"Activate the regional {organ} procurement protocol and alert "
                    f"transplant centers to review acceptance criteria."
                ),
            })
    return out


def _month_floor(period_month):
    y, m = period_month.split("-")
    return timezone.datetime(int(y), int(m), 1).date()


def _mortality_suggestions():
    out = []
    months = _last_n_months(2)
    if len(months) < 2:
        return out
    this_m, prev_m = months[0], months[1]
    for organ in ("kidney", "liver"):
        cur = sum(
            WaitingListMortality.objects.filter(period_month=this_m, organ=organ)
            .values_list("deaths_count", flat=True)
        )
        prev = sum(
            WaitingListMortality.objects.filter(period_month=prev_m, organ=organ)
            .values_list("deaths_count", flat=True)
        )
        if prev > 0 and cur > prev:
            pct = (cur - prev) / prev * 100
            if pct > 15:
                out.append({
                    "category": "mortality",
                    "severity": "critical",
                    "message": (
                        f"{organ.capitalize()} waiting-list mortality has risen "
                        f"{pct:.0f}% this month ({prev} → {cur} deaths)."
                    ),
                    "recommended_action": (
                        "Convene an emergency review of organ acceptance criteria "
                        "and prioritize the highest-urgency candidates."
                    ),
                })
    return out


def _outbreak_suggestions():
    out = []
    qs = OutbreakAlert.objects.filter(
        ended_at__isnull=True
    ).exclude(transplant_relevance_note="").select_related("governorate")
    for o in qs:
        sev = {"high": "critical", "moderate": "warning"}.get(o.severity, "info")
        out.append({
            "category": "outbreak",
            "severity": sev,
            "message": (
                f"Active {o.disease} outbreak in {o.governorate.name_en}. "
                f"{o.transplant_relevance_note}"
            ),
            "recommended_action": (
                f"Recommend suspending or screening organ procurement from "
                f"{o.governorate.name_en} hospitals until the outbreak resolves."
            ),
        })
    return out


def _capacity_suggestions():
    from django.db.models import Max

    latest_ids = (
        HospitalReadinessSnapshot.objects.values("hospital")
        .annotate(latest=Max("id"))
        .values_list("latest", flat=True)
    )
    snaps = list(HospitalReadinessSnapshot.objects.filter(id__in=list(latest_ids)))
    if not snaps:
        return []
    total_beds = sum(s.icu_beds_available for s in snaps)
    capacity = len(snaps) * ICU_BEDS_PER_HOSPITAL
    pct = (total_beds / capacity) if capacity else 1
    if pct < 0.20:
        return [{
            "category": "capacity",
            "severity": "critical",
            "message": (
                f"Critical ICU capacity shortage nationwide — only {pct * 100:.0f}% "
                f"of ICU beds available across {len(snaps)} hospitals."
            ),
            "recommended_action": (
                "Alert surgical teams and defer elective transplants until ICU "
                "capacity recovers."
            ),
        }]
    return []


def _blood_type_suggestions():
    from apps.coordination.models import Donor

    out = []
    cutoff = timezone.now() - timezone.timedelta(days=60)
    for bt in BLOOD_TYPES:
        recent = Donor.objects.filter(
            blood_type=bt, status="consented", registered_at__gte=cutoff
        ).exists()
        any_ever = Donor.objects.filter(blood_type=bt).exists()
        if any_ever and not recent:
            out.append({
                "category": "shortage",
                "severity": "warning",
                "message": (
                    f"Blood type {bt} has had no consented donors in over 60 days."
                ),
                "recommended_action": (
                    f"Launch a targeted {bt} donor awareness campaign and review "
                    f"compatible waiting-list candidates."
                ),
            })
    return out


@api_view(["GET"])
@permission_classes(SURVEILLANCE_PERMS)
def insights(request):
    """GET /api/v1/surveillance/insights — rule-based forecasting suggestions."""
    suggestions = []
    suggestions += _outbreak_suggestions()
    suggestions += _utilization_suggestions()
    suggestions += _mortality_suggestions()
    suggestions += _capacity_suggestions()
    suggestions += _blood_type_suggestions()

    order = {"critical": 0, "warning": 1, "info": 2}
    suggestions.sort(key=lambda s: order.get(s["severity"], 3))
    return Response({
        "generated_at": timezone.now().isoformat(),
        "suggestions": suggestions,
    })


@api_view(["GET"])
@permission_classes([IsStaffOrMoh])
def blood_supply_summary(request):
    """GET /api/v1/surveillance/blood-summary

    National blood-supply aggregate readable by any authenticated staff member.
    Hospital staff use this on the Capacity page; it returns only aggregate
    per-type totals plus a lightweight per-hospital breakdown (no patient data).
    """
    from django.db.models import Max

    latest_ids = (
        HospitalReadinessSnapshot.objects.values("hospital")
        .annotate(latest=Max("id"))
        .values_list("latest", flat=True)
    )
    snaps = (
        HospitalReadinessSnapshot.objects
        .filter(id__in=list(latest_ids))
        .select_related("hospital")
    )

    totals = {bt: 0 for bt in BLOOD_TYPES}
    hospitals = []
    for s in snaps:
        supply = s.blood_supply or {}
        for bt in BLOOD_TYPES:
            totals[bt] += int(supply.get(bt, 0) or 0)
        hospitals.append({
            "hospital_name": s.hospital.name_en,
            "governorate": s.hospital.governorate,
            "blood_supply": {bt: int(supply.get(bt, 0) or 0) for bt in BLOOD_TYPES},
        })

    return Response({
        "totals": totals,
        "hospitals": hospitals,
        "blood_types": BLOOD_TYPES,
    })


@api_view(["POST"])
@permission_classes([IsStaffOrMoh])
def request_blood_supply(request):
    """POST /api/v1/surveillance/request-blood

    Hospital staff request additional blood units from the Ministry of Health.
    Notifies every MoH coordinator (in-app log + best-effort email). The
    requesting hospital is always derived from the authenticated user, never
    from client input.
    """
    from django.conf import settings
    from django.core.mail import send_mail

    from apps.notifications import notify

    user = request.user
    hospital = getattr(user, "hospital", None)
    if hospital is None:
        return Response(
            {"detail": "Only hospital staff can request blood from the Ministry of Health."},
            status=403,
        )

    data = request.data or {}
    raw_types = data.get("blood_types") or []
    if isinstance(raw_types, str):
        raw_types = [raw_types]
    requested_types = [bt for bt in raw_types if bt in BLOOD_TYPES]
    note = (data.get("note") or "").strip()[:500]

    types_label = ", ".join(requested_types) if requested_types else "all blood types"
    extra = {
        "Requesting hospital": hospital.name_en,
        "Requested by": getattr(user, "full_name", "") or user.email,
        "Blood types": types_label,
    }
    if note:
        extra["Note"] = note

    recipients = notify.all_moh()
    notify.send_to_many(
        "blood_supply_request_to_moh",
        recipients,
        case_type="blood_request",
        sender_user=user,
        extra_context=extra,
    )

    moh_emails = [r.email for r in recipients if getattr(r, "email", "")]
    if moh_emails:
        body_lines = [
            f"{hospital.name_en} has requested additional blood supply.",
            "",
            f"Requested by: {extra['Requested by']}",
            f"Blood types: {types_label}",
        ]
        if note:
            body_lines += ["", f"Note: {note}"]
        send_mail(
            subject="JUMP — Blood supply request from hospital",
            message="\n".join(body_lines),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=moh_emails,
            fail_silently=True,
        )

    return Response({
        "detail": "Request sent to the Ministry of Health.",
        "notified": len(recipients),
        "blood_types": requested_types,
    })
