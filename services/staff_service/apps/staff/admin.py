from django.contrib import admin
from .models import Staff
from apps.schedules.models import Schedule, AvailableSlot


class ScheduleInline(admin.TabularInline):
    model      = Schedule
    extra      = 0
    fields     = ["day_of_week", "shift", "ward", "is_on_leave", "notes"]


class AvailableSlotInline(admin.TabularInline):
    model      = AvailableSlot
    extra      = 0
    fields     = ["day_of_week", "start_time", "end_time", "slot_duration_minutes", "is_active"]


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display   = ["employee_id", "full_name", "role", "department",
                      "specialisation", "is_active", "joined_at"]
    list_filter    = ["role", "department", "is_active"]
    search_fields  = ["employee_id", "first_name", "last_name", "email"]
    readonly_fields= ["employee_id", "created_at", "updated_at"]
    ordering       = ["role", "last_name"]
    inlines        = [ScheduleInline, AvailableSlotInline]

    fieldsets = (
        ("Identity", {
            "fields": ("employee_id", "first_name", "last_name", "email", "phone"),
        }),
        ("Role & Department", {
            "fields": ("role", "specialisation", "department", "is_active", "joined_at"),
        }),
        ("Timestamps", {
            "fields": ("created_at", "updated_at"),
            "classes": ("collapse",),
        }),
    )


@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin):
    list_display  = ["staff", "day_of_week", "shift", "ward", "is_on_leave"]
    list_filter   = ["shift", "day_of_week", "is_on_leave"]
    search_fields = ["staff__first_name", "staff__last_name", "ward"]


@admin.register(AvailableSlot)
class AvailableSlotAdmin(admin.ModelAdmin):
    list_display  = ["staff", "day_of_week", "start_time", "end_time",
                     "slot_duration_minutes", "is_active"]
    list_filter   = ["day_of_week", "is_active"]
    search_fields = ["staff__first_name", "staff__last_name"]
