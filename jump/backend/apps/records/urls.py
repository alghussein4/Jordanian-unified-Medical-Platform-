from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import DocumentViewSet, viability_for_patient, generate_viability

router = DefaultRouter()
router.register("documents", DocumentViewSet, basename="document")

urlpatterns = [
    path("", include(router.urls)),
    path("viability/generate", generate_viability),
    path("viability/<int:patient_id>", viability_for_patient),
]
