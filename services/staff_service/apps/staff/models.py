from django.db import models
from datetime import date


class Staff(models.Model):
    ROLE_CHOICES = [
        ("doctor",      "Doctor"),
        ("nurse",       "Nurse"),
        ("admin",       "Admin"),
        ("technician",  "Technician"),
    ]

    employee_id    = models.CharField(max_length=20, unique=True, editable=False, db_index=True)
    first_name     = models.CharField(max_length=100)
    last_name      = models.CharField(max_length=100)
    role           = models.CharField(max_length=20, choices=ROLE_CHOICES, db_index=True)
    specialisation = models.CharField(max_length=150, blank=True)
    department     = models.CharField(max_length=100, db_index=True)
    phone          = models.CharField(max_length=15)
    email          = models.EmailField(unique=True)
    is_active      = models.BooleanField(default=True)
    joined_at      = models.DateField(default=date.today)
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "staff"
        ordering = ["role", "last_name"]
        indexes  = [
            models.Index(fields=["department", "role"]),
            models.Index(fields=["is_active"]),
        ]

    def save(self, *args, **kwargs):
        if not self.employee_id:
            prefix_map = {
                "doctor": "DR", "nurse": "NR",
                "admin": "AD", "technician": "TC",
            }
            prefix = prefix_map.get(self.role, "ST")
            count  = Staff.objects.filter(role=self.role).count()
            self.employee_id = f"{prefix}{(count + 1):04d}"
        super().save(*args, **kwargs)

    @property
    def full_name(self):
        prefix = "Dr." if self.role == "doctor" else ""
        return f"{prefix} {self.first_name} {self.last_name}".strip()

    def __str__(self):
        return f"{self.employee_id} — {self.full_name} ({self.department})"
