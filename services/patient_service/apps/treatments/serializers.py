from rest_framework import serializers
from .models import TreatmentRecord


class TreatmentSerializer(serializers.ModelSerializer):
    class Meta:
        model  = TreatmentRecord
        fields = ["id", "patient", "doctor_id", "treatment",
                  "prescription", "notes", "created_at"]
        read_only_fields = ["id", "created_at"]
