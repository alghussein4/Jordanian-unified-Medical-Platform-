from django.urls import path
from .views import suitability, recipient_risk, drug_interaction

urlpatterns = [
    path("suitability", suitability),
    path("recipient-risk", recipient_risk),
    path("drug-interaction", drug_interaction),
]
