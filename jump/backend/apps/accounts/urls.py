from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .admin_views import UserAdminViewSet
from .views import (
    ActivateAccountView,
    HospitalListView,
    LoginView,
    MeView,
    MohHospitalAssignmentListView,
    NeurologistsAtMyHospitalView,
    RegisterView,
    SignupView,
    ThrottledTokenRefreshView,
)

router = DefaultRouter()
router.register(r"users", UserAdminViewSet, basename="users")

urlpatterns = [
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("auth/refresh", ThrottledTokenRefreshView.as_view(), name="auth-refresh"),
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/signup", SignupView.as_view(), name="auth-signup"),
    path("auth/signup/", SignupView.as_view(), name="auth-signup-slash"),
    path("auth/activate/<uidb64>/<token>", ActivateAccountView.as_view(), name="auth-activate"),
    path("me", MeView.as_view(), name="me"),
    path("hospitals", HospitalListView.as_view(), name="hospital-list"),
    path(
        "accounts/moh-assignments/",
        MohHospitalAssignmentListView.as_view(),
        name="moh-assignments-list",
    ),
    path(
        "accounts/neurologists/",
        NeurologistsAtMyHospitalView.as_view(),
        name="neurologists-list",
    ),
    path("", include(router.urls)),
]
