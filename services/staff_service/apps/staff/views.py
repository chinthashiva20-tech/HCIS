"""
apps/staff/views.py
StaffViewSet with AWS S3 (profile photos), CloudWatch (shift metrics) + Pandas exports.
"""

import io
from datetime import date

import numpy as np
import pandas as pd
from django.db.models import Count
from django.http import HttpResponse
from rest_framework import viewsets, status, filters, parsers
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend

from .models import Staff
from apps.schedules.models import Schedule, AvailableSlot
from .serializers import (
    StaffListSerializer, StaffDetailSerializer,
    ScheduleSerializer, AvailableSlotSerializer,
)
from utils.aws.s3 import upload_profile_photo, get_profile_photo_url, upload_schedule_export
from utils.aws.cloudwatch import publish_shift_coverage, publish_staff_on_duty, publish_leave_count


class StaffViewSet(viewsets.ModelViewSet):
    """
    GET    /staff/                         - list (filterable, searchable)
    POST   /staff/                         - create staff member
    GET    /staff/<id>/                    - detail + schedules + slots
    PATCH  /staff/<id>/                    - partial update

    GET    /staff/<id>/schedule/           - weekly schedule
    POST   /staff/<id>/schedule/           - set/upsert schedule entry
    GET    /staff/<id>/slots/              - availability slots
    POST   /staff/<id>/slots/             - add availability slot

    GET    /staff/on-duty/                 - on duty today + CloudWatch metrics
    GET    /staff/by-department/           - grouped by department
    GET    /staff/doctors/                 - all active doctors
    GET    /staff/workload-analysis/       - Pandas + NumPy workload stats

    POST   /staff/<id>/photo/             - upload profile photo → S3
    GET    /staff/<id>/photo/             - get S3 photo URL

    GET    /staff/export-schedule/         - export weekly schedule as CSV (Pandas) → S3
    """

    queryset         = Staff.objects.prefetch_related("schedules", "available_slots").all()
    filter_backends  = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["role", "department", "is_active"]
    search_fields    = ["first_name", "last_name", "employee_id", "specialisation"]
    ordering_fields  = ["last_name", "department", "role", "joined_at"]
    ordering         = ["role", "last_name"]

    def get_serializer_class(self):
        return StaffListSerializer if self.action == "list" else StaffDetailSerializer

    # ── Schedule (upsert) ─────────────────────────────────────────────────────

    @action(detail=True, methods=["get", "post"])
    def schedule(self, request, pk=None):
        staff = self.get_object()
        if request.method == "GET":
            serializer = ScheduleSerializer(staff.schedules.all(), many=True)
            return Response({"staff": staff.full_name, "schedule": serializer.data})

        serializer = ScheduleSerializer(data={**request.data, "staff": staff.id})
        serializer.is_valid(raise_exception=True)
        Schedule.objects.update_or_create(
            staff=staff,
            day_of_week=serializer.validated_data["day_of_week"],
            defaults={
                "shift":       serializer.validated_data["shift"],
                "ward":        serializer.validated_data["ward"],
                "is_on_leave": serializer.validated_data.get("is_on_leave", False),
                "notes":       serializer.validated_data.get("notes", ""),
            },
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    # ── Available Slots ───────────────────────────────────────────────────────

    @action(detail=True, methods=["get", "post"])
    def slots(self, request, pk=None):
        staff = self.get_object()
        if request.method == "GET":
            slots = staff.available_slots.filter(is_active=True)
            return Response(AvailableSlotSerializer(slots, many=True).data)

        serializer = AvailableSlotSerializer(data={**request.data, "staff": staff.id})
        serializer.is_valid(raise_exception=True)
        serializer.save(staff=staff)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    # ── On Duty + CloudWatch ──────────────────────────────────────────────────

    @action(detail=False, methods=["get"])
    def on_duty(self, request):
        """Return on-duty staff + publish metrics to CloudWatch."""
        day_map = {0:"mon",1:"tue",2:"wed",3:"thu",4:"fri",5:"sat",6:"sun"}
        today   = day_map[date.today().weekday()]

        on_duty_ids = Schedule.objects.filter(
            day_of_week=today, is_on_leave=False
        ).values_list("staff_id", flat=True)

        qs      = Staff.objects.filter(id__in=on_duty_ids, is_active=True)
        doctors = qs.filter(role="doctor").count()
        nurses  = qs.filter(role="nurse").count()
        total   = qs.count()

        # Publish CloudWatch metrics (fire-and-forget)
        publish_staff_on_duty(total_on_duty=total, doctors=doctors, nurses=nurses)

        # Per-department coverage metrics
        for dept_info in (
            Staff.objects.filter(is_active=True)
            .values("department")
            .annotate(total=Count("id"))
        ):
            dept_name  = dept_info["department"]
            total_dept = dept_info["total"]
            on_duty_dept = qs.filter(department=dept_name).count()
            publish_shift_coverage(dept_name, on_duty_dept, total_dept)

        serializer = StaffListSerializer(qs, many=True)
        return Response({
            "date":    str(date.today()),
            "count":   total,
            "doctors": doctors,
            "nurses":  nurses,
            "staff":   serializer.data,
        })

    # ── By Department ─────────────────────────────────────────────────────────

    @action(detail=False, methods=["get"])
    def by_department(self, request):
        departments = (
            Staff.objects.filter(is_active=True)
            .values("department")
            .annotate(total=Count("id"))
            .order_by("department")
        )
        result = {}
        for dept in departments:
            name    = dept["department"]
            members = Staff.objects.filter(department=name, is_active=True)
            on_leave= Schedule.objects.filter(staff__in=members, is_on_leave=True).count()
            publish_leave_count(name, on_leave)      # CloudWatch metric
            result[name] = {
                "total":    dept["total"],
                "on_leave": on_leave,
                "staff":    StaffListSerializer(members, many=True).data,
            }
        return Response(result)

    # ── Doctors (for appointment_service) ─────────────────────────────────────

    @action(detail=False, methods=["get"])
    def doctors(self, request):
        dept = request.query_params.get("department")
        qs   = Staff.objects.filter(role="doctor", is_active=True)
        if dept:
            qs = qs.filter(department=dept)
        return Response({"count": qs.count(), "doctors": StaffDetailSerializer(qs, many=True).data})

    # ── Pandas + NumPy: Workload Analysis ─────────────────────────────────────

    @action(detail=False, methods=["get"], url_path="workload-analysis")
    def workload_analysis(self, request):
        """
        GET /staff/workload-analysis/
        Use Pandas + NumPy to analyse staff distribution and workload.
        Returns department stats, role distribution, and statistical summaries.
        """
        staff_qs  = Staff.objects.filter(is_active=True)
        sched_qs  = Schedule.objects.select_related("staff").all()

        if not staff_qs.exists():
            return Response({"detail": "No staff records found."})

        # Build DataFrames with Pandas
        staff_df  = pd.DataFrame(list(staff_qs.values(
            "id", "role", "department", "specialisation", "joined_at"
        )))
        sched_df  = pd.DataFrame(list(sched_qs.values(
            "staff_id", "shift", "day_of_week", "is_on_leave"
        ))) if sched_qs.exists() else pd.DataFrame()

        # ── Department distribution ───────────────────────────────────────────
        dept_dist = (
            staff_df.groupby("department")["id"]
            .count()
            .reset_index(name="count")
            .to_dict(orient="records")
        )

        # ── Role distribution ─────────────────────────────────────────────────
        role_dist = (
            staff_df.groupby("role")["id"]
            .count()
            .reset_index(name="count")
            .to_dict(orient="records")
        )

        # ── NumPy stats on staff counts per department ────────────────────────
        counts = np.array([d["count"] for d in dept_dist])
        numpy_stats = {
            "mean_staff_per_department":   round(float(np.mean(counts)), 2),
            "std_dev":                     round(float(np.std(counts)), 2),
            "min":                         int(np.min(counts)),
            "max":                         int(np.max(counts)),
            "median":                      float(np.median(counts)),
            "p25":                         float(np.percentile(counts, 25)),
            "p75":                         float(np.percentile(counts, 75)),
            "most_staffed_department":     dept_dist[int(np.argmax(counts))]["department"],
            "least_staffed_department":    dept_dist[int(np.argmin(counts))]["department"],
        }

        # ── Shift distribution ────────────────────────────────────────────────
        shift_dist = {}
        if not sched_df.empty:
            shift_dist = (
                sched_df.groupby("shift")["staff_id"]
                .count()
                .to_dict()
            )

        # ── On-leave analysis ─────────────────────────────────────────────────
        on_leave_count = 0
        if not sched_df.empty:
            on_leave_count = int(sched_df["is_on_leave"].sum())

        return Response({
            "total_active_staff":   int(staff_df.shape[0]),
            "department_distribution": dept_dist,
            "role_distribution":    role_dist,
            "shift_distribution":   shift_dist,
            "on_leave_today":       on_leave_count,
            "statistical_summary":  numpy_stats,
        })

    # ── AWS S3: Profile Photo Upload ──────────────────────────────────────────

    @action(
        detail=True, methods=["post"],
        url_path="photo",
        parser_classes=[parsers.MultiPartParser, parsers.FormParser],
    )
    def upload_photo(self, request, pk=None):
        """POST /staff/<id>/photo/ — upload staff profile photo to S3."""
        staff    = self.get_object()
        file_obj = request.FILES.get("photo")
        if not file_obj:
            return Response({"detail": "No photo provided."}, status=400)

        s3_url = upload_profile_photo(
            file_bytes=file_obj.read(),
            employee_id=staff.employee_id,
            filename=file_obj.name,
        )
        if not s3_url:
            return Response({"detail": "S3 upload failed."}, status=502)

        return Response(
            {"message": "Photo uploaded.", "photo_url": s3_url},
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"], url_path="photo")
    def get_photo(self, request, pk=None):
        """GET /staff/<id>/photo/ — retrieve S3 profile photo URL."""
        staff = self.get_object()
        url   = get_profile_photo_url(staff.employee_id)
        if not url:
            return Response({"detail": "No profile photo found."}, status=404)
        return Response({"employee_id": staff.employee_id, "photo_url": url})

    # ── Pandas: Schedule Export → S3 ─────────────────────────────────────────

    @action(detail=False, methods=["get"], url_path="export-schedule")
    def export_schedule(self, request):
        """
        GET /staff/export-schedule/?department=Cardiology
        Export weekly schedule as CSV using Pandas → upload to S3 → return URL.
        """
        dept   = request.query_params.get("department")
        sched_qs = Schedule.objects.select_related("staff").all()
        if dept:
            sched_qs = sched_qs.filter(staff__department=dept)

        records = list(sched_qs.values(
            "staff__employee_id", "staff__first_name", "staff__last_name",
            "staff__role", "staff__department",
            "day_of_week", "shift", "ward", "is_on_leave",
        ))

        if not records:
            return Response({"detail": "No schedule data found."}, status=404)

        df = pd.DataFrame(records)
        df.columns = [
            "Employee ID", "First Name", "Last Name", "Role",
            "Department", "Day", "Shift", "Ward", "On Leave",
        ]
        df = df.sort_values(["Department", "Day", "Shift"])

        csv_bytes = df.to_csv(index=False).encode("utf-8")
        filename  = f"schedule_{dept or 'all'}_{date.today()}.csv"
        s3_url    = upload_schedule_export(csv_bytes, filename)

        if not s3_url:
            # Fallback: return direct download
            response = HttpResponse(csv_bytes, content_type="text/csv")
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response

        return Response({
            "message":  "Schedule exported to S3.",
            "s3_url":   s3_url,
            "filename": filename,
            "rows":     len(df),
        })
