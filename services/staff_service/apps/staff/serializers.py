from rest_framework import serializers
from .models import Staff
from apps.schedules.models import Schedule, AvailableSlot


class AvailableSlotSerializer(serializers.ModelSerializer):
    class Meta:
        model  = AvailableSlot
        fields = ["id", "staff", "day_of_week", "start_time",
                  "end_time", "slot_duration_minutes", "is_active"]
        read_only_fields = ["id"]


class ScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Schedule
        fields = ["id", "staff", "shift", "day_of_week",
                  "ward", "is_on_leave", "notes"]
        read_only_fields = ["id"]


class StaffListSerializer(serializers.ModelSerializer):
    full_name     = serializers.ReadOnlyField()
    patient_count = serializers.SerializerMethodField()

    class Meta:
        model  = Staff
        fields = ["id", "employee_id", "full_name", "role",
                  "department", "specialisation", "is_active", "patient_count"]

    def get_patient_count(self, obj):
        # Placeholder — real count would be fetched from patient_service
        return 0


class StaffDetailSerializer(serializers.ModelSerializer):
    full_name = serializers.ReadOnlyField()
    schedules = ScheduleSerializer(many=True, read_only=True)
    available_slots = AvailableSlotSerializer(many=True, read_only=True)

    class Meta:
        model  = Staff
        fields = [
            "id", "employee_id", "first_name", "last_name", "full_name",
            "role", "specialisation", "department", "phone", "email",
            "is_active", "joined_at", "created_at", "updated_at",
            "schedules", "available_slots",
        ]
        read_only_fields = ["id", "employee_id", "created_at", "updated_at"]

    def validate_email(self, value):
        qs = Staff.objects.filter(email=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A staff member with this email already exists.")
        return value
