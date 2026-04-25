from django.urls import path
from .views import TreatmentListCreateView, TreatmentDetailView

urlpatterns = [
    path("<str:patient_id>/treatments/",
         TreatmentListCreateView.as_view(), name="treatment-list"),
    path("<str:patient_id>/treatments/<int:pk>/",
         TreatmentDetailView.as_view(), name="treatment-detail"),
]
