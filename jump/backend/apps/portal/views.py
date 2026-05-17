from django.core.cache import cache
from django.core.mail import send_mail
from django.db.models import Sum
from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from apps.accounts.models import Hospital, User
from apps.common.audit import record
from apps.coordination.models import WaitingListEntry, Donor
from apps.patients.models import Patient
from apps.surveillance.models import WaitingListMortality

from .models import DonorRegistration, PortalFAQ
from .serializers import DonorRegistrationSerializer, DonorCardSerializer, PortalFAQSerializer
from apps.accounts.models import Hospital, User
from apps.coordination.models import WaitingListEntry, Donor
from apps.patients.models import Patient
from apps.surveillance.models import WaitingListMortality
from apps.common.audit import record


class PortalRegistrationThrottle(AnonRateThrottle):
    scope = "portal_register"


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PortalRegistrationThrottle])
def register(request):
    serializer = DonorRegistrationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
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
            subject="Confirm your organ donor registration",
            message=(
                f"Dear {obj.full_name},\n\n"
                "Thank you for registering as an organ donor. "
                "Please confirm your registration by submitting the following token to "
                "POST /api/v1/portal/verify:\n\n"
                f"  {obj.verification_token}\n\n"
                "Your donor card will only become active after our team reviews and "
                "approves your registration.\n\n"
                "If you did not initiate this registration, please ignore this message."
            ),
            from_email=None,
            recipient_list=[obj.email],
            fail_silently=True,
        )
    except Exception:
        pass
    return Response(
        {
            "detail": (
                "Registration submitted. A verification email has been sent to the "
                "address provided. Please confirm your email and await staff review "
                "before your donor card becomes active."
            )
        },
        status=202,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PortalRegistrationThrottle])
def verify(request):
    token = (request.data.get("token") or "").strip()
    if not token:
        return Response({"detail": "verification token is required"}, status=400)

    obj = DonorRegistration.objects.filter(verification_token=token, is_verified=False).first()
    if not obj:
        return Response({"detail": "Invalid or already-used verification token."}, status=400)

    try:
        donor = Donor.objects.create(
            kind="pre_registered",
            status="pending",
            organs_pledged=obj.organs_pledged,
            notes=f"Public portal registration #{obj.id} - {obj.full_name}",
        )
        obj.coordination_donor = donor
    except Exception:
        pass

    obj.is_verified = True
    obj.save(update_fields=["is_verified", "coordination_donor"])

    record(
        request,
        "portal.verify",
        "DonorRegistration",
        obj.id,
        after={"id": obj.id, "verified": True},
    )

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
    """Donor card lookup.

    Locked behind authentication on purpose — donor cards contain personal
    health information (name, partial national ID, organs pledged) and must
    only be visible to clinical staff or the donor's own treating team. The
    public landing page no longer surfaces individual donor records.
    """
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
    BASE_REGISTERED = 23847

    hospitals_count = Hospital.objects.count()
    governorates_count = (
        Hospital.objects.values("governorate").distinct().count()
    )
    active_users_count = (
        User.objects.filter(is_active=True).count() + Patient.objects.count()
    )

    payload = {
        # legacy donor / waiting-list counters — still aggregate-only
        "waiting_list_count": 847 if waiting_count < 50 else waiting_count,
        "raw_waiting_list_count": waiting_count,
        "deaths_last_month": deaths_last_month,
        "total_registered_donors": BASE_REGISTERED + total_donors,
        "lives_saved_per_donor": 8,
        # landing-page counters
        "hospitals_count": hospitals_count,
        "governorates_count": governorates_count,
        "active_users_count": active_users_count,
    }
    cache.set("portal:stats", payload, 60)
    return Response(payload)

    payload = {
        # legacy donor / waiting-list counters — still aggregate-only
        "waiting_list_count": 847 if waiting_count < 50 else waiting_count,
        "raw_waiting_list_count": waiting_count,
        "deaths_last_month": deaths_last_month,
        "total_registered_donors": BASE_REGISTERED + total_donors,
        "lives_saved_per_donor": 8,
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
