"""Explicit Django settings for the dedicated Supabase test project.

Use only for intentional schema/migration checks against the test project.
Keep automated Django tests on ``settings_local`` so they cannot mutate a
remote database. Production settings do not import this module.
"""

import os
import sys

from django.core.exceptions import ImproperlyConfigured

from .settings_local import *  # noqa: F403


_EXPECTED_PROJECT_REF = "vizgzxritdfgssyodlgh"
_project_ref = os.environ.get("SUPABASE_TEST_PROJECT_REF", "")
_password = os.environ.get("SUPABASE_TEST_DB_PASSWORD", "")

if _project_ref != _EXPECTED_PROJECT_REF:
    raise ImproperlyConfigured(
        "SUPABASE_TEST_PROJECT_REF must match the dedicated test project."
    )

if not _password:
    raise ImproperlyConfigured(
        "Set SUPABASE_TEST_DB_PASSWORD in the ignored .env.local file."
    )

if "test" in sys.argv[1:]:
    raise ImproperlyConfigured(
        "Do not run Django's test suite against remote Supabase. "
        "Use RealEstateDemo.settings_local instead."
    )

# Supabase's IPv4 session pooler for the test project in Singapore.
UPLOAD_STORAGE_BACKEND = "filesystem"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "postgres",
        "USER": f"postgres.{_EXPECTED_PROJECT_REF}",
        "PASSWORD": _password,
        "HOST": "aws-1-ap-southeast-1.pooler.supabase.com",
        "PORT": "5432",
        "OPTIONS": {"sslmode": "require"},
        "DISABLE_SERVER_SIDE_CURSORS": True,
    }
}
