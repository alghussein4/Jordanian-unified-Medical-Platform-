from django.utils import timezone
from rest_framework import viewsets, generics, status
from rest_framework.decorators import api_view, permission_classes, action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import (
    Donor,
    WaitingListEntry,
    Match,
    FamilyConsentPackage,
    TransplantReadinessScore,
)
from .serializers import (
    DonorSerializer,
    WaitingListEntrySerializer,
    MatchSerializer,
    FamilyConsentPackageSerializer,
    ReadinessSerializer,
)
from apps.common.permissions import IsMoh, IsHospitalStaff
from apps.common.audit import record


class IsMohOrHospitalStaff(IsAuthenticated):
    """Either MoH or hospital staff (DOCTOR / LAB_TECH) can read coordination data."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return getattr(request.user, "role", None) in ("MOH", "DOCTOR", "LAB_TECH")


CONSENT_TEMPLATE_AR = """\
حضرة عائلة المتبرع المحترمة،

نتقدم إليكم بأعمق مشاعر التعازي. وفقاً للتقييم الطبي، فإن قريبكم في حالة وفاة دماغية لا رجعة فيها. نطلب منكم النظر في تكريم إرثه عبر التبرع بالأعضاء، وهو فعل خير قد ينقذ حياة حتى ثمانية أشخاص.

التوجيه الديني:
• فتوى دار الإفتاء الأردنية (سنّة): التبرع بالأعضاء جائز شرعاً ويُعدّ صدقة جارية.
• مرجعية السيد السيستاني (شيعة): التبرع جائز إذا تحقق إنقاذ حياة المسلم أو غيره.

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
• Jordanian Iftaa Department (Sunni) fatwa: organ donation is permissible and considered an ongoing charity (sadaqa jariya).
• Sayyid al-Sistani (Shia) ruling: organ donation is permissible when it saves a life.

Dignity assurance:
• All procedures are conducted with the utmost respect and privacy.
• Your relative's appearance at funeral rites will not be affected.
• The Ministry of Health covers all associated costs.

A dedicated MoH coordinator is available around the clock to accompany you.
"""

FATWA_REFS = [
    {"authority": "Jordanian Iftaa Department", "school": "Sunni", "ruling": "permitted"},
    {"authority": "Sayyid al-Sistani", "school": "Shia", "ruling": "permitted"},
    {"authority": "Al-Azhar Sharia Council", "school": "Sunni", "ruling": "permitted"},
]


class DonorViewSet(viewsets.ModelViewSet):
    queryset = Donor.objects.all()
    serializer_class = DonorSerializer
    permission_classes = [IsMohOrHospitalStaff]

    def perform_create(self, serializer):
        donor = serializer.save(
            attending_user=self.request.user if self.request.user.is_authenticated else None
        )
        record(self.request, "donor.create", "Donor", donor.id, after=DonorSerializer(donor).data)


class WaitingListView(generics.ListAPIView):
    serializer_class = WaitingListEntrySerializer
    permission_classes = [IsMohOrHospitalStaff]

    def get_queryset(self):
        qs = WaitingListEntry.objects.all()
        organ = self.request.query_params.get("organ")
        urgency = self.request.query_params.get("urgency")
        if organ:
            qs = qs.filter(organ_needed=organ)
        if urgency:
            qs = qs.filter(urgency=urgency)
        # critical first, then urgent, then routine
        urgency_rank = {"critical": 0, "urgent": 1, "routine": 2}
        return sorted(qs, key=lambda e: (urgency_rank.get(e.urgency, 3), e.listed_at))


class MatchViewSet(viewsets.ModelViewSet):
    queryset = Match.objects.all()
    serializer_class = MatchSerializer
    permission_classes = [IsMohOrHospitalStaff]

    def get_queryset(self):
        qs = Match.objects.all()
        st = self.request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        return qs

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsMoh])
    def approve(self, request, pk=None):
        match = self.get_object()
        before = MatchSerializer(match).data
        match.status = "approved"
        match.approved_by_moh = request.user
        match.save()
        record(request, "match.approve", "Match", match.id, before=before, after=MatchSerializer(match).data)
        return Response(MatchSerializer(match).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsMoh])
    def connect(self, request, pk=None):
        match = self.get_object()
        before = MatchSerializer(match).data
        match.status = "connected"
        match.save()
        record(request, "match.connect", "Match", match.id, before=before, after=MatchSerializer(match).data)
        return Response(MatchSerializer(match).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def generate_family_consent(request):
    donor_id = request.data.get("donor_id")
    if not donor_id:
        return Response({"detail": "donor_id required"}, status=400)
    donor = Donor.objects.filter(id=donor_id).first()
    if not donor:
        return Response({"detail": "donor not found"}, status=404)
    pkg_text = CONSENT_TEMPLATE_AR + "\n\n---\n\n" + CONSENT_TEMPLATE_EN
    pkg = FamilyConsentPackage.objects.create(
        donor=donor, package_text=pkg_text, fatwa_refs=FATWA_REFS
    )
    record(request, "family_consent.generate", "FamilyConsentPackage", pkg.id)
    return Response(FamilyConsentPackageSerializer(pkg).data, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def readiness_for_match(request, match_id):
    match = Match.objects.filter(id=match_id).first()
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
