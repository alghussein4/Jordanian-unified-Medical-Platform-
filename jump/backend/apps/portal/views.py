from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone
from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from apps.accounts.models import Hospital, User
from apps.common.audit import record
from apps.coordination.models import WaitingListEntry, Match
from apps.patients.models import Patient
from apps.surveillance.models import WaitingListMortality

from .models import DonorRegistration, PortalFAQ
from .serializers import DonorRegistrationSerializer, DonorCardSerializer, PortalFAQSerializer


class PortalRegistrationThrottle(AnonRateThrottle):
    scope = "portal_register"


_REGISTER_SUBJECT = "Organ donor registration request received"
_REGISTER_EMAIL_BODY = (
    "We have received a donor registration request associated with this "
    "email address.\n\n"
    "Your request is now pending review by our clinical staff. No further "
    "action is required from you at this time. You will be notified once "
    "your registration has been reviewed.\n\n"
    "If you did not initiate this request, please ignore this message."
)
_REGISTER_202 = {
    "detail": (
        "Registration received. Please await staff review — your donor card "
        "will be accessible once your registration has been approved."
    )
}


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PortalRegistrationThrottle])
def register(request):
    # This endpoint ALWAYS returns the same 202 response with the same email
    # content regardless of whether the payload is valid, the NID already
    # exists, or the payload is malformed — so that no response variation
    # (status code, body, or email content/timing) reveals whether a given
    # national ID is already in the donor registry.
    #
    # The verification-token-in-email pattern is deliberately NOT used here:
    # emailing a token only for valid-new submissions (not duplicates) creates
    # a distinguishable email side-channel even when HTTP responses are uniform.
    # Since email confirmation no longer gates any authoritative action
    # (is_verified is now set exclusively by staff review), the token email
    # adds no security value and only creates the enumeration oracle.
    raw_nid = (request.data.get("national_id") or "").strip()
    submitted_email = (request.data.get("email") or "").strip()

    if raw_nid and DonorRegistration.objects.filter(national_id=raw_nid).exists():
        if submitted_email:
            try:
                send_mail(
                    subject=_REGISTER_SUBJECT,
                    message=_REGISTER_EMAIL_BODY,
                    from_email=None,
                    recipient_list=[submitted_email],
                    fail_silently=True,
                )
            except Exception:
                pass
        return Response(_REGISTER_202, status=202)

    serializer = DonorRegistrationSerializer(data=request.data)
    if not serializer.is_valid():
        # Silently discard invalid submissions — same response as all other
        # paths so callers cannot distinguish a duplicate NID from a bad payload.
        return Response(_REGISTER_202, status=202)

    with transaction.atomic():
        obj = serializer.save()
        record(
            request,
            "portal.register",
            "DonorRegistration",
            obj.id,
            after={
                "id": obj.id,
                "organs_pledged": obj.organs_pledged,
                "signed_at": str(obj.signed_at),
            },
        )
    try:
        send_mail(
            subject=_REGISTER_SUBJECT,
            message=_REGISTER_EMAIL_BODY,
            from_email=None,
            recipient_list=[obj.email],
            fail_silently=True,
        )
    except Exception:
        pass
    return Response(_REGISTER_202, status=202)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PortalRegistrationThrottle])
def verify(request):
    token = (request.data.get("token") or "").strip()
    if not token:
        return Response({"detail": "verification token is required"}, status=400)

    # Only match tokens that have not yet been used (email_confirmed=False).
    # is_verified is NOT checked here because that flag is now set exclusively
    # by staff after identity review; email-only confirmation does not produce a
    # verified record.
    obj = DonorRegistration.objects.filter(
        verification_token=token, email_confirmed=False
    ).first()
    if not obj:
        return Response({"detail": "Invalid or already-used verification token."}, status=400)

    with transaction.atomic():
        # Only mark the email address as confirmed. Creating a coordination
        # Donor object and setting is_verified=True are deliberately deferred
        # to staff review: email-token possession proves only that the
        # registrant controls the supplied address, NOT that they are the
        # national-ID holder named in the record. An attacker who registers a
        # victim's identity with their own email would otherwise create an
        # authoritative "verified" donor record and coordination entry.
        obj.email_confirmed = True
        obj.save(update_fields=["email_confirmed"])

        record(
            request,
            "portal.verify",
            "DonorRegistration",
            obj.id,
            after={"id": obj.id, "email_confirmed": True},
        )

    # Certificate and coordination_donor creation are intentionally omitted.
    # They must be triggered by staff approval, not by public email confirmation.
    return Response(
        {
            "detail": (
                "Email confirmed. Your registration is now pending staff review. "
                "Your donor card will be accessible once approved."
            )
        },
        status=200,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def card(request, qr_token):
    """Donor card lookup — clinical staff only.

    Donor cards contain personal health information (name, partial national ID,
    organs pledged) and must only be visible to clinical staff or MoH
    coordinators. Patient accounts are explicitly excluded: public self-signup
    is open to anyone, so IsAuthenticated alone would allow any internet user
    who obtained a QR token to read donor PHI.
    """
    if request.user.role == "PATIENT":
        return Response({"detail": "Not found."}, status=404)
    obj = (
        DonorRegistration.objects
        .select_related("coordination_donor")
        .filter(
            qr_token=qr_token,
            is_verified=True,
            coordination_donor__status="consented",
        )
        .first()
    )
    if not obj:
        return Response({"detail": "not found"}, status=404)
    return Response(DonorCardSerializer(obj).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def stats(request):
    """Public landing-page stats.

    Returns aggregate counts only — never any individual donor record. The
    landing page renders these next to the welcome copy so the public can see
    the scale of the platform without exposing any patient identifiers.

    The whole payload is cached in Redis for 60 seconds — these counts are
    public marketing figures, so a minute of staleness is fine and it spares
    Postgres from running 5 COUNT queries on every landing-page hit.
    """
    cached = cache.get("portal:stats")
    if cached is not None:
        return Response(cached)

    waiting_count = WaitingListEntry.objects.count()
    deaths_last_month_row = WaitingListMortality.objects.order_by("-period_month").first()
    deaths_last_month = WaitingListMortality.objects.filter(
        period_month=deaths_last_month_row.period_month if deaths_last_month_row else ""
    ).aggregate(total=Sum("deaths_count"))["total"] or 0
    total_donors = DonorRegistration.objects.filter(
        is_verified=True,
        coordination_donor__status="consented",
    ).count()

    hospitals_count = Hospital.objects.count()
    governorates_count = (
        Hospital.objects.values("governorate").distinct().count()
    )
    active_users_count = (
        User.objects.filter(is_active=True).count() + Patient.objects.count()
    )

    payload = {
        # legacy donor / waiting-list counters — aggregate-only, all DB-backed
        "waiting_list_count": waiting_count,
        "deaths_last_month": deaths_last_month,
        "total_registered_donors": total_donors,
        # landing-page counters
        "hospitals_count": hospitals_count,
        "governorates_count": governorates_count,
        "active_users_count": active_users_count,
    }
    cache.set("portal:stats", payload, 60)
    return Response(payload)


class FAQList(generics.ListAPIView):
    serializer_class = PortalFAQSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        qs = PortalFAQ.objects.all()
        cat = self.request.query_params.get("category")
        if cat:
            qs = qs.filter(category=cat)
        return qs


@api_view(["GET"])
@permission_classes([AllowAny])
def awareness(request):
    """Public organ donation awareness portal — structured educational content.

    Statistics are computed live from the database. The only exception is
    ``lives_saved_per_donor``, an external international medical estimate (WHO)
    that has no DB source and is therefore returned alongside an explicit
    ``lives_saved_per_donor_source`` attribution so the frontend can label it
    as an external figure rather than a JUMP platform metric.
    """
    # Average time recipients have currently spent on the waiting list.
    now = timezone.now()
    listed_dates = list(WaitingListEntry.objects.values_list("listed_at", flat=True))
    if listed_dates:
        avg_seconds = sum((now - d).total_seconds() for d in listed_dates) / len(listed_dates)
        average_wait_years = round(avg_seconds / (365.25 * 24 * 3600), 1)
    else:
        average_wait_years = 0

    # Real share of the active waiting list per organ, computed from the DB
    # instead of hardcoded percentages.
    organ_counts = {
        row["organ_needed"]: row["c"]
        for row in WaitingListEntry.objects.values("organ_needed").annotate(c=Count("id"))
    }
    total_waiting = sum(organ_counts.values())

    def waitlist_pct(organ_key):
        if not total_waiting:
            return 0
        return round(100 * organ_counts.get(organ_key, 0) / total_waiting)

    return Response({
        "hero": {
            "title_en": "Save Lives Through Organ Donation",
            "title_ar": "انقذ ارواحا من خلال التبرع بالاعضاء",
            "subtitle_en": "One donor can save up to 8 lives and improve the lives of up to 50 more people.",
            "subtitle_ar": "يمكن لمتبرع واحد ان ينقذ ما يصل الى 8 ارواح ويحسن حياة 50 شخصا اخر.",
        },
        "statistics": {
            "patients_on_waitlist": WaitingListEntry.objects.count(),
            "average_wait_years": average_wait_years,
            # External medical estimate (not a JUMP platform metric). Returned
            # with an explicit source so the frontend can attribute it.
            "lives_saved_per_donor": 8,
            "lives_saved_per_donor_source_en": "World Health Organization estimate",
            "lives_saved_per_donor_source_ar": "تقدير منظمة الصحة العالمية",
            "registered_donors_jordan": DonorRegistration.objects.filter(
                is_verified=True
            ).count(),
            "transplants_performed": Match.objects.filter(status="connected").count(),
            "hospitals_authorized": Hospital.objects.filter(
                is_transplant_authorized=True
            ).count(),
        },
        "process_steps": [
            {
                "step": 1, "icon": "register",
                "title_en": "Register Your Intent", "title_ar": "سجل نيتك",
                "body_en": "Complete the online form with your national ID and choose which organs you wish to donate.",
                "body_ar": "اكمل نموذج التسجيل برقمك الوطني واختر الاعضاء التي تود التبرع بها.",
            },
            {
                "step": 2, "icon": "verify",
                "title_en": "Verify Your Identity", "title_ar": "تحقق من هويتك",
                "body_en": "A verification link is sent to your email. Once confirmed, JUMP generates your digital donor card.",
                "body_ar": "يرسل رابط تحقق الى بريدك الالكتروني. بعد التاكيد تنشئ JUMP بطاقتك الرقمية.",
            },
            {
                "step": 3, "icon": "family",
                "title_en": "Inform Your Family", "title_ar": "اخبر عائلتك",
                "body_en": "Inform close family members of your decision. Family consent remains important in Jordan.",
                "body_ar": "اخبر افراد عائلتك المقربين بقرارك. موافقة الاسرة تبقى مهمة في الاردن.",
            },
            {
                "step": 4, "icon": "hospital",
                "title_en": "Hospital Coordination", "title_ar": "التنسيق مع المستشفى",
                "body_en": "JUMP automatically notifies the MoH coordination team who manages organ matching.",
                "body_ar": "تخطر منصة JUMP تلقائيا فريق التنسيق في وزارة الصحة لادارة مطابقة الاعضاء.",
            },
            {
                "step": 5, "icon": "match",
                "title_en": "Matching and Transplant", "title_ar": "المطابقة والزراعة",
                "body_en": "Clinical scoring algorithms prioritize recipients by urgency, blood type, and waiting time.",
                "body_ar": "ترتب الخوارزميات المرضى حسب الاولوية وتوافق الدم ومدة الانتظار.",
            },
        ],
        "educational_sections": [
            {
                "key": "what_is_donation",
                "title_en": "What Is Organ Donation?",
                "title_ar": "ما هو التبرع بالاعضاء؟",
                "body_en": (
                    "Organ donation is the surgical removal of an organ or tissue from a donor and "
                    "placement into a recipient. Jordan's transplant program currently covers the "
                    "kidneys and liver."
                ),
                "body_ar": (
                    "التبرع بالاعضاء هو استئصال عضو او نسيج جراحيا من المتبرع ووضعه لدى المتلقي. "
                    "يغطي برنامج زراعة الاعضاء في الاردن حاليا الكليتين والكبد."
                ),
            },
            {
                "key": "religious_perspective",
                "title_en": "Religious Perspective",
                "title_ar": "المنظور الديني",
                "body_en": (
                    "Islamic scholars have issued fatwas permitting organ donation when it saves lives "
                    "and the donor or family consents. The Jordanian Ministry of Awqaf confirms donation "
                    "is consistent with Islamic principles of saving life."
                ),
                "body_ar": (
                    "اصدر علماء الاسلام فتاوى تجيز التبرع بالاعضاء اذا كان ينقذ ارواحا وبموافقة المتبرع او اسرته. "
                    "تؤكد وزارة الاوقاف ان التبرع ينسجم مع مبادئ الاسلام في احياء النفس."
                ),
            },
            {
                "key": "myths_facts",
                "title_en": "Myths and Facts",
                "title_ar": "الخرافات والحقائق",
                "items": [
                    {
                        "myth_en": "Doctors won't try to save my life if I'm a donor.",
                        "fact_en": "Medical teams are legally obligated to save your life regardless of donor status.",
                        "myth_ar": "لن يسعى الاطباء لانقاذ حياتي اذا كنت متبرعا.",
                        "fact_ar": "الفرق الطبية ملزمة قانونيا بانقاذ حياتك بصرف النظر عن وضعك.",
                    },
                    {
                        "myth_en": "Only young, healthy people can donate.",
                        "fact_en": "People of all ages can donate. Medical professionals determine suitability case by case.",
                        "myth_ar": "فقط الشباب الاصحاء يمكنهم التبرع.",
                        "fact_ar": "يمكن للناس من جميع الاعمار التبرع. يحدد المختصون الاهلية حالة بحالة.",
                    },
                ],
            },
            {
                "key": "legal_framework",
                "title_en": "Legal Framework in Jordan",
                "title_ar": "الاطار القانوني في الاردن",
                "body_en": (
                    "Organ transplantation is governed by Law No. 23 of 1977 and amendments. "
                    "The Jordan Organ Transplant Center (JOTC) under the MoH oversees all "
                    "transplant activities and maintains the national waiting list."
                ),
                "body_ar": (
                    "ينظم زرع الاعضاء قانون رقم 23 لسنة 1977 وتعديلاته. "
                    "يشرف مركز زراعة الاعضاء الاردني على جميع عمليات الزرع وقائمة الانتظار الوطنية."
                ),
            },
        ],
        "organs": [
            {"key": "kidney", "en": "Kidney", "ar": "كلية", "can_live_donor": True, "waitlist_pct": waitlist_pct("kidney")},
            {"key": "liver",  "en": "Liver",  "ar": "كبد",  "can_live_donor": True, "waitlist_pct": waitlist_pct("liver")},
        ],
    })
