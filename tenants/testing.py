"""Test runner: every existing test runs inside one church's schema, like a real request does."""

from django.db import connection
from django.test.runner import DiscoverRunner


class ChurchTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        # Django adds "testserver" by copying ALLOWED_HOSTS into a plain list; keep own addresses working.
        from django.conf import settings

        from tenants.hosts import ChurchHosts

        settings.ALLOWED_HOSTS = ChurchHosts(settings.ALLOWED_HOSTS)

    def setup_databases(self, **kwargs):
        config = super().setup_databases(**kwargs)
        from tenants.models import Church, Plan

        connection.set_schema_to_public()
        church = Church(schema_name="church_test", slug="test", name="Test Church", status=Church.ACTIVE,
                        plan=Plan.objects.get(code="kingdom"), is_default=True)
        church.save(verbosity=0)
        connection.set_tenant(church)
        return config
