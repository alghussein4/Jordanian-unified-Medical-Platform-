from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    DocumentViewSet,
    ask_report_question,
    generate_patient_file_view,
    generate_viability,
    import_patient_file_view,
    viability_for_patient,
)

router = DefaultRouter()
router.register("documents", DocumentViewSet, basename="document")

urlpatterns = [
    path("", include(router.urls)),
    path("viability/generate", generate_viability),
    path("viability/<int:patient_id>", viability_for_patient),
    path("patient-file/generate/", generate_patient_file_view),
    path("patient-file/import/", import_patient_file_view),
    path("ask/", ask_report_question),
]
