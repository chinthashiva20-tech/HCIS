from django.contrib import admin
from .models import Patient


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display   = ["patient_id", "full_name", "ward", "status", "assigned_doctor_id", "admitted_at"]
    list_filter    = ["status", "ward", "gender", "blood_group"]
    search_fields  = ["patient_id", "first_name", "last_name", "phone", "diagnosis"]
    readonly_fields= ["patient_id", "admitted_at", "updated_at"]
    ordering       = ["-admitted_at"]

    fieldsets = (
        ("Personal Info", {
            "fields": ("patient_id", "first_name", "last_name", "date_of_birth",
                       "gender", "blood_group", "phone", "emergency_contact", "address"),
        }),
        ("Hospital Info", {
            "fields": ("ward", "bed_number", "status", "assigned_doctor_id"),
        }),
        ("Medical", {
            "fields": ("diagnosis", "allergies", "notes"),
        }),
        ("Timestamps", {
            "fields": ("admitted_at", "discharged_at", "updated_at"),
            "classes": ("collapse",),
        }),
    )
