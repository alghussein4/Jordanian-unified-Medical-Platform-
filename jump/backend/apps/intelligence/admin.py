from django.contrib import admin
from .models import SuitabilityAssessment, RecipientRiskAssessment, DrugInteractionCheck

for m in (SuitabilityAssessment, RecipientRiskAssessment, DrugInteractionCheck):
    admin.site.register(m)
