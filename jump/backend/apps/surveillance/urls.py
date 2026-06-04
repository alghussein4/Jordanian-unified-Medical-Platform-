from django.urls import path
from .views import (
    HospitalReadinessListView,
    UtilizationListView,
    MortalityListView,
    OutbreakListView,
    GovernorateListView,
    insights,
    blood_supply_summary,
    request_blood_supply,
)

urlpatterns = [
    path("hospitals", HospitalReadinessListView.as_view()),
    path("utilization", UtilizationListView.as_view()),
    path("mortality", MortalityListView.as_view()),
    path("outbreaks", OutbreakListView.as_view()),
    path("governorates", GovernorateListView.as_view()),
    path("insights", insights),
    path("blood-summary", blood_supply_summary),
    path("request-blood", request_blood_supply),
]
