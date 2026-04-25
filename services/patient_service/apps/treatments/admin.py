from django.contrib import admin
from .models import TreatmentRecord


@admin.register(TreatmentRecord)
class TreatmentAdmin(admin.ModelAdmin):
    list_display  = ["patient", "doctor_id", "treatment", "created_at"]
    list_filter   = ["created_at"]
    search_fields = ["patient__patient_id", "treatment", "prescription"]
    readonly_fields = ["created_at"]
