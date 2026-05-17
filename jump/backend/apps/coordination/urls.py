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
    kidney_allocation_for_donor,
    kidney_waitlist_ranked,
    liver_allocation_for_donor,
    liver_waitlist_ranked,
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
    # Clinical allocation scoring (KDPI/EPTS for kidney, MELD-Na/PELD for liver)
    path(
        "allocation/kidney/<int:donor_id>/",
        kidney_allocation_for_donor,
        name="allocation-kidney",
    ),
    path(
        "allocation/liver/<int:donor_id>/",
        liver_allocation_for_donor,
        name="allocation-liver",
    ),
    path(
        "waitlist/kidney/",
        kidney_waitlist_ranked,
        name="waitlist-kidney-ranked",
    ),
    path(
        "waitlist/liver/",
        liver_waitlist_ranked,
        name="waitlist-liver-ranked",
    ),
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
