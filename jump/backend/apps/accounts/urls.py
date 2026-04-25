from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .admin_views import UserAdminViewSet
from .views import HospitalListView, LoginView, MeView, ThrottledTokenRefreshView

router = DefaultRouter()
router.register(r"users", UserAdminViewSet, basename="users")

urlpatterns = [
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("auth/refresh", ThrottledTokenRefreshView.as_view(), name="auth-refresh"),
    path("me", MeView.as_view(), name="me"),
    path("hospitals", HospitalListView.as_view(), name="hospital-list"),
    path("", include(router.urls)),
]
