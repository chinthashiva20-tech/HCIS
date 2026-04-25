from django.db import models


class Patient(models.Model):
    GENDER_CHOICES      = [("M", "Male"), ("F", "Female"), ("O", "Other")]
    BLOOD_GROUP_CHOICES = [
        ("A+","A+"),("A-","A-"),("B+","B+"),("B-","B-"),
        ("AB+","AB+"),("AB-","AB-"),("O+","O+"),("O-","O-"),
    ]
    STATUS_CHOICES = [
        ("admitted",          "Admitted"),
        ("stable",            "Stable"),
        ("critical",          "Critical"),
        ("discharged",        "Discharged"),
        ("under_observation", "Under Observation"),
    ]

    # Identity
    patient_id  = models.CharField(max_length=20, unique=True, editable=False)
    first_name  = models.CharField(max_length=100)
    last_name   = models.CharField(max_length=100)
    date_of_birth = models.DateField()
    gender      = models.CharField(max_length=1, choices=GENDER_CHOICES)
    blood_group = models.CharField(max_length=3, choices=BLOOD_GROUP_CHOICES, blank=True)
    phone       = models.CharField(max_length=15)
    emergency_contact = models.CharField(max_length=15, blank=True)
    address     = models.TextField(blank=True)

    # Hospital
    ward        = models.CharField(max_length=100, db_index=True)
    bed_number  = models.CharField(max_length=10, blank=True)
    status      = models.CharField(max_length=20, choices=STATUS_CHOICES,
                                   default="admitted", db_index=True)
    # Plain int — references staff_service (no FK across services)
    assigned_doctor_id = models.IntegerField(null=True, blank=True)

    # Medical
    diagnosis   = models.TextField(blank=True)
    allergies   = models.TextField(blank=True)
    notes       = models.TextField(blank=True)

    # Timestamps
    admitted_at   = models.DateTimeField(auto_now_add=True, db_index=True)
    discharged_at = models.DateTimeField(null=True, blank=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "patients"
        ordering = ["-admitted_at"]
        indexes  = [
            models.Index(fields=["ward", "status"]),
            models.Index(fields=["admitted_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self.patient_id:
            last = Patient.objects.order_by("id").last()
            self.patient_id = f"P{((last.id if last else 0) + 1):05d}"
        super().save(*args, **kwargs)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def age(self):
        from datetime import date
        today = date.today()
        dob   = self.date_of_birth
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    def __str__(self):
        return f"{self.patient_id} — {self.full_name}"
