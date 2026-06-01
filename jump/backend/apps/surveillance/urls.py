from django.urls import path
from .views import (
    HospitalReadinessListView,
    UtilizationListView,
    MortalityListView,
    OutbreakListView,
    GovernorateListView,
    insights,
)

urlpatterns = [
    path("hospitals", HospitalReadinessListView.as_view()),
    path("utilization", UtilizationListView.as_view()),
    path("mortality", MortalityListView.as_view()),
    path("outbreaks", OutbreakListView.as_view()),
    path("governorates", GovernorateListView.as_view()),
    path("insights", insights),
]
