from django.db import models
from apps.patients.models import Patient


class TreatmentRecord(models.Model):
    patient    = models.ForeignKey(Patient, on_delete=models.CASCADE,
                                   related_name="treatments")
    # Plain int — references staff_service doctor (no FK cross-service)
    doctor_id  = models.IntegerField(null=True, blank=True)
    treatment  = models.TextField()
    prescription = models.TextField(blank=True)
    notes      = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "treatment_records"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Treatment for {self.patient.patient_id} on {self.created_at.date()}"
