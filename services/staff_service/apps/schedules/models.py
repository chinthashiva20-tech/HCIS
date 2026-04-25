from django.db import models
from apps.staff.models import Staff


class Schedule(models.Model):
    SHIFT_CHOICES = [
        ("morning", "Morning (07:00–15:00)"),
        ("evening", "Evening (15:00–23:00)"),
        ("night",   "Night (23:00–07:00)"),
    ]
    DAY_CHOICES = [
        ("mon", "Monday"),  ("tue", "Tuesday"),  ("wed", "Wednesday"),
        ("thu", "Thursday"),("fri", "Friday"),   ("sat", "Saturday"), ("sun", "Sunday"),
    ]

    staff        = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="schedules")
    shift        = models.CharField(max_length=10, choices=SHIFT_CHOICES)
    day_of_week  = models.CharField(max_length=3, choices=DAY_CHOICES)
    ward         = models.CharField(max_length=100)
    is_on_leave  = models.BooleanField(default=False)
    notes        = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table      = "schedules"
        unique_together = ("staff", "day_of_week")

    def __str__(self):
        return f"{self.staff.full_name} — {self.day_of_week} ({self.shift})"


class AvailableSlot(models.Model):
    DAY_OF_WEEK_CHOICES = [
        (0, "Monday"), (1, "Tuesday"),  (2, "Wednesday"), (3, "Thursday"),
        (4, "Friday"), (5, "Saturday"), (6, "Sunday"),
    ]

    staff                 = models.ForeignKey(Staff, on_delete=models.CASCADE,
                                              related_name="available_slots")
    day_of_week           = models.IntegerField(choices=DAY_OF_WEEK_CHOICES)
    start_time            = models.TimeField()
    end_time              = models.TimeField()
    slot_duration_minutes = models.PositiveIntegerField(default=30)
    is_active             = models.BooleanField(default=True)

    class Meta:
        db_table        = "available_slots"
        unique_together = ("staff", "day_of_week", "start_time")

    def __str__(self):
        return (f"{self.staff.full_name} | "
                f"{self.get_day_of_week_display()} "
                f"{self.start_time}–{self.end_time}")
