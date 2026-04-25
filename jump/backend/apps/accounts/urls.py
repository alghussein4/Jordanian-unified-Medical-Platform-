from django.urls import path
from .views import LoginView, MeView, HospitalListView

urlpatterns = [
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("me", MeView.as_view(), name="me"),
    path("hospitals", HospitalListView.as_view(), name="hospital-list"),
]
