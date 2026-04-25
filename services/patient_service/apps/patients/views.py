"""
apps/patients/views.py
PatientViewSet with AWS S3, SNS, SES + Pandas CSV import/export.
"""

import io
import pandas as pd
from django.utils import timezone
from django.http import HttpResponse
from rest_framework import viewsets, status, filters, parsers
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend

from .models import Patient
from .serializers import PatientListSerializer, PatientDetailSerializer
from utils.publisher import publish_event
from utils.aws.s3 import (
    upload_patient_document, generate_presigned_url,
    list_patient_documents, delete_patient_document,
)
from utils.aws.sns import publish_critical_alert, publish_discharge_notification
from utils.aws.ses import send_discharge_summary, send_admission_confirmation


class PatientViewSet(viewsets.ModelViewSet):
    """
    GET    /patients/                        - list (filterable, searchable, paginated)
    POST   /patients/                        - admit + SES confirmation + RabbitMQ event
    GET    /patients/<id>/                   - detail
    PATCH  /patients/<id>/                   - partial update
    POST   /patients/<id>/discharge/         - discharge + SES + SNS + RabbitMQ
    PATCH  /patients/<id>/update-status/     - status change + SNS SMS if critical
    GET    /patients/critical/               - all critical patients
    POST   /patients/<id>/documents/         - upload document → S3
    GET    /patients/<id>/documents/list/    - list S3 documents
    GET    /patients/<id>/documents/url/     - pre-signed S3 download URL
    DELETE /patients/<id>/documents/remove/  - delete S3 document
    POST   /patients/import-csv/             - bulk import from CSV (Pandas)
    GET    /patients/export-csv/             - export filtered list as CSV (Pandas)
    """

    queryset         = Patient.objects.all()
    filter_backends  = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["status", "ward", "gender", "blood_group"]
    search_fields    = ["first_name", "last_name", "patient_id", "phone", "diagnosis"]
    ordering_fields  = ["admitted_at", "last_name", "status"]
    ordering         = ["-admitted_at"]

    def get_serializer_class(self):
        return PatientListSerializer if self.action == "list" else PatientDetailSerializer

    # ── Create / Admit ────────────────────────────────────────────────────────

    def perform_create(self, serializer):
        patient = serializer.save()
        publish_event("patient.admitted", {
            "patient_id":  patient.patient_id,
            "ward":        patient.ward,
            "admitted_at": patient.admitted_at.isoformat(),
        })

    # ── Discharge ─────────────────────────────────────────────────────────────

    @action(detail=True, methods=["post"])
    def discharge(self, request, pk=None):
        """Discharge patient → MySQL + RabbitMQ + SES email + SNS topic."""
        patient = self.get_object()
        if patient.status == "discharged":
            return Response(
                {"detail": "Patient is already discharged."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        doctor_name   = request.data.get("doctor_name", "Treating Doctor")
        patient_email = request.data.get("email", "")
        prescription  = request.data.get("prescription", "")
        sns_topic_arn = request.data.get("sns_topic_arn", "")

        patient.status        = "discharged"
        patient.discharged_at = timezone.now()
        patient.save(update_fields=["status", "discharged_at", "updated_at"])

        publish_event("patient.discharged", {
            "patient_id":    patient.patient_id,
            "discharged_at": patient.discharged_at.isoformat(),
        })

        # SES — discharge summary email
        if patient_email:
            send_discharge_summary(
                to_email=patient_email,
                patient_name=patient.full_name,
                patient_id=patient.patient_id,
                ward=patient.ward,
                doctor_name=doctor_name,
                admitted_at=str(patient.admitted_at.date()),
                discharged_at=str(patient.discharged_at.date()),
                diagnosis=patient.diagnosis,
                prescription=prescription,
            )

        # SNS — department notification topic
        if sns_topic_arn:
            publish_discharge_notification(
                topic_arn=sns_topic_arn,
                patient_id=patient.patient_id,
                patient_name=patient.full_name,
                ward=patient.ward,
            )

        return Response(PatientDetailSerializer(patient).data)

    # ── Status Update + SNS Critical Alert ───────────────────────────────────

    @action(detail=True, methods=["patch"], url_path="update-status")
    def update_status(self, request, pk=None):
        """PATCH status. If critical → SNS SMS to emergency_contact."""
        patient    = self.get_object()
        new_status = request.data.get("status")
        if not new_status:
            return Response({"detail": "status field is required."}, status=400)

        patient.status = new_status
        patient.save(update_fields=["status", "updated_at"])

        if new_status == "critical" and patient.emergency_contact:
            publish_critical_alert(
                patient_id=patient.patient_id,
                patient_name=patient.full_name,
                ward=patient.ward,
                phone=patient.emergency_contact,
            )

        return Response(PatientDetailSerializer(patient).data)

    # ── Critical List ─────────────────────────────────────────────────────────

    @action(detail=False, methods=["get"])
    def critical(self, request):
        qs = Patient.objects.filter(status="critical")
        return Response({
            "count":    qs.count(),
            "patients": PatientListSerializer(qs, many=True).data,
        })

    # ── AWS S3: Upload Document ───────────────────────────────────────────────

    @action(
        detail=True, methods=["post"],
        url_path="documents",
        parser_classes=[parsers.MultiPartParser, parsers.FormParser],
    )
    def upload_document(self, request, pk=None):
        """POST /patients/<id>/documents/ — upload file to S3."""
        patient  = self.get_object()
        file_obj = request.FILES.get("file")
        if not file_obj:
            return Response({"detail": "No file provided."}, status=400)

        s3_url = upload_patient_document(
            file_bytes=file_obj.read(),
            patient_id=patient.patient_id,
            filename=file_obj.name,
            content_type=file_obj.content_type or "application/octet-stream",
        )
        if not s3_url:
            return Response({"detail": "S3 upload failed."}, status=502)

        return Response(
            {"message": "Uploaded.", "s3_url": s3_url, "filename": file_obj.name},
            status=status.HTTP_201_CREATED,
        )

    # ── AWS S3: List Documents ────────────────────────────────────────────────

    @action(detail=True, methods=["get"], url_path="documents/list")
    def list_documents(self, request, pk=None):
        """GET /patients/<id>/documents/list/ — list all S3 documents."""
        patient = self.get_object()
        docs    = list_patient_documents(patient.patient_id)
        return Response({"patient_id": patient.patient_id, "documents": docs})

    # ── AWS S3: Pre-signed URL ────────────────────────────────────────────────

    @action(detail=True, methods=["get"], url_path="documents/url")
    def document_url(self, request, pk=None):
        """GET /patients/<id>/documents/url/?filename=report.pdf"""
        patient  = self.get_object()
        filename = request.query_params.get("filename")
        if not filename:
            return Response({"detail": "filename query param required."}, status=400)
        url = generate_presigned_url(patient.patient_id, filename)
        if not url:
            return Response({"detail": "Could not generate pre-signed URL."}, status=502)
        return Response({"presigned_url": url, "expires_in_seconds": 3600})

    # ── AWS S3: Delete Document ───────────────────────────────────────────────

    @action(detail=True, methods=["delete"], url_path="documents/remove")
    def delete_document(self, request, pk=None):
        """DELETE /patients/<id>/documents/remove/?filename=report.pdf"""
        patient  = self.get_object()
        filename = request.query_params.get("filename")
        if not filename:
            return Response({"detail": "filename query param required."}, status=400)
        ok = delete_patient_document(patient.patient_id, filename)
        if not ok:
            return Response({"detail": "Delete failed or file not found."}, status=502)
        return Response({"message": f"Deleted {filename} from S3."})

    # ── Pandas: Bulk CSV Import ───────────────────────────────────────────────

    @action(
        detail=False, methods=["post"],
        url_path="import-csv",
        parser_classes=[parsers.MultiPartParser],
    )
    def import_csv(self, request):
        """
        POST /patients/import-csv/
        Bulk admit patients from a CSV file using Pandas.
        Required columns: first_name, last_name, date_of_birth, gender, phone, ward
        Optional columns: blood_group, bed_number, diagnosis, allergies
        """
        file_obj = request.FILES.get("file")
        if not file_obj:
            return Response({"detail": "No CSV file provided."}, status=400)

        try:
            df = pd.read_csv(io.StringIO(file_obj.read().decode("utf-8")))
        except Exception as exc:
            return Response({"detail": f"Failed to parse CSV: {exc}"}, status=400)

        required = {"first_name", "last_name", "date_of_birth", "gender", "phone", "ward"}
        missing  = required - set(df.columns)
        if missing:
            return Response(
                {"detail": f"Missing required columns: {sorted(missing)}"},
                status=400,
            )

        # Pandas data cleaning
        df = df.where(pd.notnull(df), None)
        for col in ["first_name", "last_name", "ward"]:
            df[col] = df[col].str.strip()
        df["phone"] = df["phone"].astype(str).str.strip()

        created, errors = [], []
        for idx, row in df.iterrows():
            try:
                patient = Patient(
                    first_name    = row["first_name"],
                    last_name     = row["last_name"],
                    date_of_birth = row["date_of_birth"],
                    gender        = row["gender"],
                    phone         = row["phone"],
                    ward          = row["ward"],
                    blood_group   = row.get("blood_group") or "",
                    bed_number    = row.get("bed_number") or "",
                    diagnosis     = row.get("diagnosis") or "",
                    allergies     = row.get("allergies") or "",
                )
                patient.save()
                created.append(patient.patient_id)
                publish_event("patient.admitted", {
                    "patient_id":  patient.patient_id,
                    "ward":        patient.ward,
                    "admitted_at": patient.admitted_at.isoformat(),
                })
            except Exception as exc:
                errors.append({"row": idx + 2, "error": str(exc)})

        return Response({
            "total_rows":    len(df),
            "created_count": len(created),
            "error_count":   len(errors),
            "created_ids":   created,
            "errors":        errors,
        }, status=status.HTTP_201_CREATED)

    # ── Pandas: CSV Export ────────────────────────────────────────────────────

    @action(detail=False, methods=["get"], url_path="export-csv")
    def export_csv(self, request):
        """
        GET /patients/export-csv/?ward=Cardiology&status=admitted
        Export filtered patient list as a downloadable CSV using Pandas.
        """
        qs = Patient.objects.all()
        ward    = request.query_params.get("ward")
        pstatus = request.query_params.get("status")
        if ward:
            qs = qs.filter(ward=ward)
        if pstatus:
            qs = qs.filter(status=pstatus)

        records = list(qs.values(
            "patient_id", "first_name", "last_name", "date_of_birth",
            "gender", "blood_group", "phone", "ward", "bed_number",
            "status", "assigned_doctor_id", "diagnosis", "admitted_at", "discharged_at",
        ))

        if not records:
            return Response({"detail": "No patients match the given filters."}, status=404)

        df = pd.DataFrame(records)
        df["admitted_at"]   = pd.to_datetime(df["admitted_at"]).dt.strftime("%Y-%m-%d %H:%M")
        df["discharged_at"] = pd.to_datetime(df["discharged_at"]).dt.strftime("%Y-%m-%d %H:%M")
        df = df.fillna("")
        df.columns = [c.replace("_", " ").title() for c in df.columns]

        response = HttpResponse(df.to_csv(index=False), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="patients_export.csv"'
        return response
