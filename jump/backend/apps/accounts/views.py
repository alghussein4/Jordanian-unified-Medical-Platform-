from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.common.audit import record as audit_record
from apps.common.permissions import IsMoh

from .admin_serializers import UserAdminCreateSerializer, UserAdminListSerializer
from .emails import send_verification_email
from .models import HOSPITAL_STAFF_ROLES, Hospital, MohHospitalAssignment, User
from .serializers import (
    HospitalSerializer,
    JumpTokenObtainPairSerializer,
    MohHospitalAssignmentSerializer,
    SignupSerializer,
    UserSerializer,
)


class LoginView(TokenObtainPairView):
    serializer_class = JumpTokenObtainPairSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token_refresh"


class MeView(generics.RetrieveAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class HospitalListView(generics.ListAPIView):
    queryset = Hospital.objects.all().order_by("name_en")
    serializer_class = HospitalSerializer
    permission_classes = [permissions.AllowAny]


class RegisterView(generics.CreateAPIView):
    """MoH-only user provisioning alias at /api/v1/auth/register/.

    Mirrors the behaviour of /api/v1/users/ POST so the frontend
    registration screen has a clean, dedicated endpoint.
    """

    serializer_class = UserAdminCreateSerializer
    permission_classes = [permissions.IsAuthenticated, IsMoh]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user, generated_password = serializer.save()
            audit_record(
                request,
                "user.create",
                "User",
                user.id,
                after={
                    "id": user.id,
                    "email": user.email,
                    "full_name": user.full_name,
                    "role": user.role,
                    "hospital_id": user.hospital_id,
                    "is_active": user.is_active,
                },
            )
        out = UserAdminListSerializer(user).data
        if generated_password:
            out["generated_password"] = generated_password
        return Response(out, status=status.HTTP_201_CREATED)


class SignupView(generics.CreateAPIView):
    """Public account self-registration at /api/v1/auth/signup.

    Open to anyone. Creates a PATIENT or hospital-staff account (never MoH).
    All accounts start inactive. A one-time activation link is emailed to the
    registrant to verify mailbox ownership before the account becomes usable.
    Hospital-staff accounts additionally require administrator approval after
    email verification.
    """

    serializer_class = SignupSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "signup"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user = serializer.save()
            audit_record(
                request,
                "user.signup",
                "User",
                user.id,
                after={
                    "id": user.id,
                    "email": user.email,
                    "username": user.username,
                    "role": user.role,
                    "hospital_id": user.hospital_id,
                },
            )
        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        frontend_base = settings.FRONTEND_BASE_URL.rstrip("/")
        activation_url = f"{frontend_base}/activate/{uidb64}/{token}"
        email_sent = send_verification_email(
            to_email=user.email,
            full_name=user.full_name,
            activation_url=activation_url,
        )
        needs_staff_approval = getattr(serializer, "_needs_staff_approval", False)
        if needs_staff_approval:
            detail = (
                "Account created. Please check your email and click the verification "
                "link to confirm your address. Your account will also require "
                "administrator approval before you can sign in."
            )
        elif email_sent:
            detail = (
                "Account created. Please check your email and click the verification "
                "link to activate your account."
            )
        else:
            detail = (
                "Account created, but the verification email could not be sent. "
                "Please contact support to activate your account."
            )
        return Response(
            {
                "detail": detail,
                "email": user.email,
                "email_sent": email_sent,
                "pending_activation": True,
            },
            status=status.HTTP_201_CREATED,
        )


class ActivateAccountView(APIView):
    """One-time email-verification endpoint.

    GET /api/v1/auth/activate/<uidb64>/<token>

    Validates the HMAC token produced by Django's default_token_generator at
    signup time. On success the account is activated (is_active=True) and the
    user is redirected to the frontend login page. The token is single-use:
    Django's generator invalidates it once last_login or password changes.
    """

    permission_classes = [permissions.AllowAny]

    def get(self, request, uidb64, token):
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            user = None

        if user is None or not default_token_generator.check_token(user, token):
            return Response(
                {"detail": "This activation link is invalid or has already been used."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if user.is_active:
            return Response(
                {"detail": "Account is already active. You can sign in now."},
                status=status.HTTP_200_OK,
            )

        if user.role in HOSPITAL_STAFF_ROLES:
            return Response(
                {
                    "detail": (
                        "Email verified. Your account is now pending administrator "
                        "approval. You will be able to sign in once your hospital "
                        "activates your account."
                    ),
                    "verified": True,
                    "pending_approval": True,
                },
                status=status.HTTP_200_OK,
            )

        user.is_active = True
        user.save(update_fields=["is_active"])
        audit_record(
            request,
            "user.activate",
            "User",
            user.id,
            after={"id": user.id, "email": user.email, "is_active": True},
        )
        return Response(
            {
                "detail": "Email verified. Your account is now active. You can sign in.",
                "verified": True,
                "pending_approval": False,
            },
            status=status.HTTP_200_OK,
        )


class NeurologistsAtMyHospitalView(generics.ListAPIView):
    """List active NEUROLOGIST users at the caller's hospital.

    Round 3: doctors/coordinators use this to populate the
    "Initiate brain-death protocol" assignment modal. MoH callers see
    every neurologist (filterable by hospital).
    """

    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        u = self.request.user
        qs = User.objects.filter(role="NEUROLOGIST", is_active=True).order_by("full_name")
        hospital_id = self.request.query_params.get("hospital")
        if u.role == "MOH":
            if hospital_id:
                qs = qs.filter(hospital_id=hospital_id)
            return qs
        if not u.hospital_id:
            return User.objects.none()
        return qs.filter(hospital=u.hospital)


class MohHospitalAssignmentListView(generics.ListAPIView):
    """Read-only list of (MoH coordinator → hospital) assignments. MoH-only."""

    serializer_class = MohHospitalAssignmentSerializer
    permission_classes = [permissions.IsAuthenticated, IsMoh]
    queryset = (
        MohHospitalAssignment.objects
        .select_related("moh_user", "hospital")
        .order_by("hospital__name_en", "-is_primary")
    )

    def get_queryset(self):
        qs = super().get_queryset()
        moh_user = self.request.query_params.get("moh_user")
        hospital = self.request.query_params.get("hospital")
        if moh_user:
            qs = qs.filter(moh_user_id=moh_user)
        if hospital:
            qs = qs.filter(hospital_id=hospital)
        return qs
