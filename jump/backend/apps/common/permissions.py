from rest_framework.permissions import BasePermission

# Imported lazily inside methods to avoid an import cycle at startup.


class RoleRequired(BasePermission):
    """Permission class that checks against the User.role field.

    Usage::

        class MyView(...):
            permission_classes = [IsAuthenticated, RoleRequired]
            allowed_roles = ("MOH",)
    """

    def has_permission(self, request, view):
        allowed = getattr(view, "allowed_roles", None)
        if not allowed:
            return True
        user = request.user
        if not user or not user.is_authenticated:
            return False
        return user.role in allowed


class IsMoh(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role == "MOH")


class IsHospitalStaff(BasePermission):
    """Any of: DOCTOR, LAB_TECH, NURSE, RADIOLOGIST, HOSPITAL_COORDINATOR.

    The single source of truth for the role set is
    ``apps.accounts.models.HOSPITAL_STAFF_ROLES``.
    """

    def has_permission(self, request, view):
        from apps.accounts.models import HOSPITAL_STAFF_ROLES
        u = request.user
        return bool(
            u and u.is_authenticated and u.role in HOSPITAL_STAFF_ROLES
        )


class IsDoctor(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role == "DOCTOR")


class IsNeurologist(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role == "NEUROLOGIST")


class IsPatient(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role == "PATIENT")
