from rest_framework import serializers
from .models import Patient


class PatientListSerializer(serializers.ModelSerializer):
    full_name = serializers.ReadOnlyField()
    age       = serializers.ReadOnlyField()

    class Meta:
        model  = Patient
        fields = [
            "id", "patient_id", "full_name", "age", "gender",
            "ward", "bed_number", "status", "assigned_doctor_id",
            "admitted_at", "blood_group",
        ]


class PatientDetailSerializer(serializers.ModelSerializer):
    full_name = serializers.ReadOnlyField()
    age       = serializers.ReadOnlyField()

    class Meta:
        model  = Patient
        fields = "__all__"
        read_only_fields = ["id", "patient_id", "admitted_at", "updated_at"]

    def validate_phone(self, value):
        if not value.replace("+", "").replace("-", "").isdigit():
            raise serializers.ValidationError("Phone must contain only digits.")
        return value
