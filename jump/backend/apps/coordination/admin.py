from django.contrib import admin
from .models import Donor, WaitingListEntry, Match, FamilyConsentPackage, TransplantReadinessScore

for m in (Donor, WaitingListEntry, Match, FamilyConsentPackage, TransplantReadinessScore):
    admin.site.register(m)
