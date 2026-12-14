"""
URLs for Ecclesia Connect, the members app. The only money pages are a member's own
giving and the church's summary for accountability (portal.finances); there is no
data entry, donor list or payroll here.
"""

from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import appicons, pwa
from core import views as core_views
from core.views import health
from portal import views

urlpatterns = [
    path("healthz/", health, name="health"),
    path("manifest.webmanifest", pwa.manifest, name="manifest"),
    path("app-icon/<str:variant>-<int:size>.png", appicons.app_icon, name="app_icon"),
    path("sw.js", pwa.service_worker, name="service_worker"),
    path("offline/", pwa.offline, name="offline"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("privacy/", core_views.privacy, name="privacy"),
    path("logout/", auth_views.LogoutView.as_view(next_page="login"), name="logout"),
    path("", include("portal.urls")),
]

handler403 = "portal.views.error_403"
handler404 = "portal.views.error_404"
