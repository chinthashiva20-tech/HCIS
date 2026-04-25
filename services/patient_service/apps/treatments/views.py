from rest_framework import generics, status
from rest_framework.response import Response
from apps.patients.models import Patient
from .models import TreatmentRecord
from .serializers import TreatmentSerializer


class TreatmentListCreateView(generics.ListCreateAPIView):
    """
    GET  /patients/<patient_id>/treatments/   - list treatment history
    POST /patients/<patient_id>/treatments/   - add new treatment record
    """
    serializer_class = TreatmentSerializer

    def get_queryset(self):
        pid = self.kwargs["patient_id"]
        try:
            patient = Patient.objects.get(patient_id=pid)
            return TreatmentRecord.objects.filter(patient=patient)
        except Patient.DoesNotExist:
            return TreatmentRecord.objects.none()

    def create(self, request, *args, **kwargs):
        pid = self.kwargs["patient_id"]
        try:
            patient = Patient.objects.get(patient_id=pid)
        except Patient.DoesNotExist:
            return Response({"detail": f"Patient '{pid}' not found."},
                            status=status.HTTP_404_NOT_FOUND)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(patient=patient)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class TreatmentDetailView(generics.RetrieveDestroyAPIView):
    """
    GET    /patients/<patient_id>/treatments/<id>/
    DELETE /patients/<patient_id>/treatments/<id>/
    """
    serializer_class = TreatmentSerializer
    queryset         = TreatmentRecord.objects.all()
