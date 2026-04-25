from rest_framework.permissions import BasePermission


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
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role in ("DOCTOR", "LAB_TECH"))


class IsDoctor(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role == "DOCTOR")
