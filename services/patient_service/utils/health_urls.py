from django.urls import path
from django.http import JsonResponse


def health(request):
    return JsonResponse({"service": "patient_service", "status": "ok"})


urlpatterns = [
    path("", health, name="health"),
]
