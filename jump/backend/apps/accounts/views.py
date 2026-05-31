from django.db import transaction
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.common.audit import record as audit_record
from apps.common.permissions import IsMoh

from .admin_serializers import UserAdminCreateSerializer, UserAdminListSerializer
from .emails import send_credentials_email
from .models import Hospital, MohHospitalAssignment, User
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

    Open to anyone. Creates a PATIENT or hospital-staff account (never MoH),
    generates a username, and emails login credentials to the registrant.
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
        email_sent = send_credentials_email(
            to_email=user.email,
            full_name=user.full_name,
            username=user.username,
            login_email=user.email,
            password=getattr(serializer, "_raw_password", ""),
            role=user.get_role_display(),
        )
        pending = getattr(serializer, "_pending_activation", False)
        if pending:
            detail = (
                "Account created and is pending administrator approval. You will "
                "be able to sign in once your hospital activates your account."
            )
        elif email_sent:
            detail = "Account created. Your login credentials have been emailed to you."
        else:
            detail = (
                "Account created, but the credentials email could not be sent. "
                "Please contact support or use password recovery."
            )
        return Response(
            {
                "detail": detail,
                "username": user.username,
                "email": user.email,
                "email_sent": email_sent,
                "pending_activation": pending,
            },
            status=status.HTTP_201_CREATED,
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
