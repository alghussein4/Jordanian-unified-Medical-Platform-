from django.db import transaction
from rest_framework import viewsets, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.common.audit import record as audit_record
from apps.common.permissions import IsMoh

from .models import User
from .admin_serializers import (
    UserAdminListSerializer,
    UserAdminCreateSerializer,
    UserAdminUpdateSerializer,
)


def _user_snapshot(user: User) -> dict:
    """Compact, log-safe representation of a user for the audit trail."""
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "hospital_id": user.hospital_id,
        "is_active": user.is_active,
    }


class UserAdminViewSet(viewsets.ModelViewSet):
    """MOH-only user provisioning endpoint.

    The Ministry of Health is the single source of truth for who can log in
    to JUMP and in what capacity. This viewset lets the MOH coordinator:

    * list all staff accounts (optionally filter by role / hospital)
    * create a new account (DOCTOR, LAB_TECH, MOH)
    * update a user's role, hospital assignment, or active flag
    * deactivate (soft-delete) a user account

    Hospital staff and patients cannot reach this endpoint.
    """

    permission_classes = [IsAuthenticated, IsMoh]
    queryset = User.objects.select_related("hospital").order_by("-created_at")

    def get_serializer_class(self):
        if self.action == "create":
            return UserAdminCreateSerializer
        if self.action in ("update", "partial_update"):
            return UserAdminUpdateSerializer
        return UserAdminListSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        role = self.request.query_params.get("role")
        hospital = self.request.query_params.get("hospital")
        active = self.request.query_params.get("active")
        if role:
            qs = qs.filter(role=role.upper())
        if hospital:
            qs = qs.filter(hospital_id=hospital)
        if active in ("true", "false"):
            qs = qs.filter(is_active=active == "true")
        return qs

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
                after=_user_snapshot(user),
            )
        out = UserAdminListSerializer(user).data
        # If the MOH coordinator did not provide a password, we generated one
        # and surface it exactly once so it can be handed to the new user.
        if generated_password:
            out["generated_password"] = generated_password
        return Response(out, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        before = _user_snapshot(instance)
        # Defend against an MOH coordinator demoting / deactivating themselves
        # via a direct API call — the UI also blocks this, but the API is the
        # ultimate authority.
        if instance.id == request.user.id:
            new_role = request.data.get("role")
            new_active = request.data.get("is_active")
            if new_role is not None and new_role != instance.role:
                raise ValidationError(
                    {"role": "You cannot change your own role."}
                )
            if new_active is False:
                raise ValidationError(
                    {"is_active": "You cannot deactivate your own account."}
                )
        with transaction.atomic():
            response = super().update(request, *args, **kwargs)
            instance.refresh_from_db()
            audit_record(
                request,
                "user.update",
                "User",
                instance.id,
                before=before,
                after=_user_snapshot(instance),
            )
        return response

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if user.id == request.user.id:
            return Response(
                {"detail": "You cannot deactivate your own account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        before = _user_snapshot(user)
        with transaction.atomic():
            # Soft-delete so audit trails / FKs survive.
            user.is_active = False
            user.save(update_fields=["is_active"])
            audit_record(
                request,
                "user.deactivate",
                "User",
                user.id,
                before=before,
                after=_user_snapshot(user),
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
