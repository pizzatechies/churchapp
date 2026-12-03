from django.apps import AppConfig


class TenantsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "tenants"
    verbose_name = "Ecclesia platform"

    def ready(self):
        # Churches' own web addresses are allowed hosts too (see tenants/hosts.py).
        from .hosts import install

        install()
