from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),
    path("staff/",  include("apps.staff.urls")),
    path("health/", include("utils.health_urls")),
]
