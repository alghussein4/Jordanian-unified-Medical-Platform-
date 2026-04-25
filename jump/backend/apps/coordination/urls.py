from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    DonorViewSet,
    WaitingListView,
    MatchViewSet,
    generate_family_consent,
    readiness_for_match,
)

router = DefaultRouter()
router.register("donors", DonorViewSet, basename="donor")
router.register("matches", MatchViewSet, basename="match")

urlpatterns = [
    path("waiting-list", WaitingListView.as_view()),
    path("family-consent/generate", generate_family_consent),
    path("readiness/<int:match_id>", readiness_for_match),
    path("", include(router.urls)),
]
