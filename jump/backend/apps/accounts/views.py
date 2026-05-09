from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.common.audit import record as audit_record
from apps.common.permissions import IsMoh

from .admin_serializers import UserAdminCreateSerializer, UserAdminListSerializer
from .models import Hospital, MohHospitalAssignment, User
from .serializers import (
    HospitalSerializer,
    JumpTokenObtainPairSerializer,
    MohHospitalAssignmentSerializer,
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
