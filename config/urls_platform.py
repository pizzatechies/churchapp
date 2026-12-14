"""Addresses outside any church on the admin app: the platform console and the church finder."""

from django.urls import include, path

from core.views import health, privacy
from tenants import views

urlpatterns = [
    path("healthz/", health, name="health"),
    path("privacy/", privacy, name="privacy"),
    path("platform/", include("tenants.urls")),
    path("", views.find_church, name="find_church"),
]

handler403 = "tenants.views.error_403"
handler404 = "tenants.views.error_404"
handler500 = "tenants.views.error_500"
