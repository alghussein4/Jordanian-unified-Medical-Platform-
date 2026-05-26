from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    ClinicalNoteListCreateView,
    PatientViewSet,
    MyProfileView,
    MyHistoryView,
    MyLabsView,
    MyVitalsView,
    MyHospitalsView,
    MyRelativesView,
)

router = DefaultRouter()
router.register("patients", PatientViewSet, basename="patient")

urlpatterns = [
    # Patient portal routes must come before the router so that
    # "my" is not treated as a <pk> by the patients/<pk>/history/ pattern.
    path("patients/my/profile/",   MyProfileView.as_view(),   name="my-profile"),
    path("patients/my/history/",   MyHistoryView.as_view(),   name="my-history"),
    path("patients/my/labs/",      MyLabsView.as_view(),      name="my-labs"),
    path("patients/my/vitals/",    MyVitalsView.as_view(),    name="my-vitals"),
    path("patients/my/hospitals/", MyHospitalsView.as_view(), name="my-hospitals"),
    path("patients/my/relatives/", MyRelativesView.as_view(), name="my-relatives"),
    # Clinical Notes
    path("patients/<int:patient_pk>/notes/", ClinicalNoteListCreateView.as_view(), name="patient-notes"),
    path("", include(router.urls)),
]
