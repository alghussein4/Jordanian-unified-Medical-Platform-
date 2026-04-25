from django.contrib import admin
from .models import (
    Governorate,
    HospitalReadinessSnapshot,
    OrganUtilizationStat,
    WaitingListMortality,
    OutbreakAlert,
)

for m in (Governorate, HospitalReadinessSnapshot, OrganUtilizationStat, WaitingListMortality, OutbreakAlert):
    admin.site.register(m)
