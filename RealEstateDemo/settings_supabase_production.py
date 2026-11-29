"""Guarded settings for initializing the new, empty production Supabase DB.

This module is for explicit schema setup only. Railway continues to use its
normal production settings and environment variables.
"""

import os
import sys

from django.core.exceptions import ImproperlyConfigured

from .settings_local import *  # noqa: F403


_EXPECTED_PROJECT_REF = "fcucgudcacxgmmjfnvan"
_project_ref = os.environ.get("SUPABASE_PRODUCTION_PROJECT_REF", "")
_password = os.environ.get("SUPABASE_PRODUCTION_DB_PASSWORD", "")

if _project_ref != _EXPECTED_PROJECT_REF:
    raise ImproperlyConfigured(
        "SUPABASE_PRODUCTION_PROJECT_REF must match the new production project."
    )

if not _password:
    raise ImproperlyConfigured(
        "Set SUPABASE_PRODUCTION_DB_PASSWORD in the ignored .env.local file."
    )

_management_args = []
_skip_next = False
for _arg in sys.argv[1:]:
    if _skip_next:
        _skip_next = False
        continue
    if _arg == "--settings":
        _skip_next = True
        continue
    if _arg.startswith("--settings="):
        continue
    _management_args.append(_arg)

_command_index = next(
    (index for index, arg in enumerate(_management_args) if not arg.startswith("-")),
    None,
)
_command = _management_args[_command_index] if _command_index is not None else ""
_command_args = (
    _management_args[_command_index + 1 :]
    if _command_index is not None
    else []
)

if _command not in {"check", "showmigrations", "migrate"}:
    raise ImproperlyConfigured(
        "This settings module is limited to check, showmigrations, and migrate."
    )
if _command in {"check", "showmigrations"} and _command_args:
    raise ImproperlyConfigured(
        "This settings module allows only plain check and showmigrations commands."
    )
if _command == "migrate" and any(
    arg not in {"--noinput", "--plan"} for arg in _command_args
):
    raise ImproperlyConfigured(
        "This settings module allows only full forward migration with --noinput or --plan."
    )

# Keep this setup process away from production object storage.
UPLOAD_STORAGE_BACKEND = "filesystem"

# Session pooler for the Singapore production project.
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
