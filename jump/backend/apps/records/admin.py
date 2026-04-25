from django.contrib import admin
from .models import Document, ExtractedField, ImagingFinding, OrganViabilityAssessment

for m in (Document, ExtractedField, ImagingFinding, OrganViabilityAssessment):
    admin.site.register(m)
