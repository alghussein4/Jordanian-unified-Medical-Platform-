from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    BrainDeathByPatientView,
    BrainDeathConfirmationViewSet,
    DonorViewSet,
    LivingDonorApplicationViewSet,
    LivingDonorProfileViewSet,
    MatchViewSet,
    WaitingListView,
    assign_neurologists,
    generate_family_consent,
    readiness_for_match,
)

router = DefaultRouter()
router.register("donors", DonorViewSet, basename="donor")
router.register("matches", MatchViewSet, basename="match")
router.register("living-donors", LivingDonorApplicationViewSet, basename="living-donor")
router.register("living-donor-profiles", LivingDonorProfileViewSet, basename="living-donor-profile")
router.register("brain-death", BrainDeathConfirmationViewSet, basename="brain-death")

urlpatterns = [
    path("waiting-list", WaitingListView.as_view()),
    path("family-consent/generate", generate_family_consent),
    path("readiness/<int:match_id>", readiness_for_match),
    # GET-by-patient. Registered AFTER the router so the router's
    # /brain-death/{pk}/ pattern still wins for numeric pks; this one
    # accepts the same URL shape but is opt-in via /by-patient/.
    path(
        "brain-death/by-patient/<int:patient_id>/",
        BrainDeathByPatientView.as_view(),
        name="brain-death-by-patient",
    ),
    path(
        "brain-death/assign-neurologists/",
        assign_neurologists,
        name="brain-death-assign-neurologists",
    ),
    path("", include(router.urls)),
]
