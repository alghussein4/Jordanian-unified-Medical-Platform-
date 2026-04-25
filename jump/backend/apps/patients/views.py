from rest_framework import viewsets, mixins, generics
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Patient, MedicalHistoryEntry
from .serializers import PatientSerializer, MedicalHistoryEntrySerializer


class PatientViewSet(viewsets.ModelViewSet):
    queryset = Patient.objects.all()
    serializer_class = PatientSerializer

    def perform_create(self, serializer):
        serializer.save(registered_by=self.request.user if self.request.user.is_authenticated else None)

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        entries = MedicalHistoryEntry.objects.filter(patient_id=pk)
        return Response(MedicalHistoryEntrySerializer(entries, many=True).data)
