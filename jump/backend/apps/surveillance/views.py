from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from apps.common.permissions import IsMoh
from apps.common.scoping import apply_moh_hospital_scope

from .models import (
    Governorate,
    HospitalReadinessSnapshot,
    OrganUtilizationStat,
    WaitingListMortality,
    OutbreakAlert,
)
from .serializers import (
    GovernorateSerializer,
    HospitalReadinessSerializer,
    OrganUtilizationSerializer,
    WaitingListMortalitySerializer,
    OutbreakAlertSerializer,
)


# Surveillance is a national-oversight feature — only the Ministry of Health
# can read these endpoints. Hospital staff see their own data through the
# coordination + records APIs instead.
SURVEILLANCE_PERMS = [IsAuthenticated, IsMoh]


class HospitalReadinessListView(generics.ListAPIView):
    serializer_class = HospitalReadinessSerializer
    permission_classes = SURVEILLANCE_PERMS

    def get_queryset(self):
        # latest snapshot per hospital
        from django.db.models import Max
        latest_ids = (
            HospitalReadinessSnapshot.objects.values("hospital")
            .annotate(latest=Max("id"))
            .values_list("latest", flat=True)
        )
        qs = HospitalReadinessSnapshot.objects.filter(id__in=list(latest_ids))
        return apply_moh_hospital_scope(qs, self.request, "hospital")


class UtilizationListView(generics.ListAPIView):
    serializer_class = OrganUtilizationSerializer
    permission_classes = SURVEILLANCE_PERMS

    def get_queryset(self):
        period = self.request.query_params.get("period")
        qs = OrganUtilizationStat.objects.all()
        if period:
            qs = qs.filter(period_month=period)
        return qs


class MortalityListView(generics.ListAPIView):
    serializer_class = WaitingListMortalitySerializer
    permission_classes = SURVEILLANCE_PERMS

    def get_queryset(self):
        period = self.request.query_params.get("period")
        qs = WaitingListMortality.objects.all()
        if period:
            qs = qs.filter(period_month=period)
        return qs


class OutbreakListView(generics.ListAPIView):
    serializer_class = OutbreakAlertSerializer
    permission_classes = SURVEILLANCE_PERMS

    def get_queryset(self):
        active = self.request.query_params.get("active")
        qs = OutbreakAlert.objects.all()
        if active == "true":
            qs = qs.filter(ended_at__isnull=True)
        return qs


class GovernorateListView(generics.ListAPIView):
    queryset = Governorate.objects.all()
    serializer_class = GovernorateSerializer
    permission_classes = SURVEILLANCE_PERMS
