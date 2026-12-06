import csv
import io
import logging
import uuid

from django.contrib import messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from rentals.models import Lease, Unit
from rentals.services import send_tenant_credentials_email

from .admin_portal_views import admin_required
from .importers.existing_tenants import (
    ALL_COLUMNS,
    create_existing_tenants,
    parse_csv_upload,
    template_csv_text,
    validate_current_rows,
)


logger = logging.getLogger(__name__)


@admin_required
def admin_import_existing_tenants(request):
    """Import current residents as active leases, without inventing old payments."""
    context = {
        "back_url": reverse("admin_tenants"),
        "errors": [],
        "preview_rows": [],
        "preview_token": "",
        "uploaded_file_name": "",
        "manual_values": [{}],
        "available_units": [],
    }

    if request.method == "GET" and request.GET.get("template") == "1":
        response = HttpResponse(template_csv_text(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="existing_tenants_template.csv"'
        return response

    blocked_unit_ids = Lease.objects.filter(
        status__in=(Lease.STATUS_ACTIVE, Lease.STATUS_PENDING_PAYMENT)
    ).values("unit_id")
    context["available_units"] = Unit.objects.filter(
        is_active=True,
        status="AVAILABLE",
    ).exclude(pk__in=blocked_unit_ids).order_by("number")

    if request.method == "GET":
        request.session.pop("existing_tenant_import_preview", None)
        return render(request, "admin_portal/tenant_import.html", context)

    if request.POST.get("action") == "confirm":
        preview = request.session.get("existing_tenant_import_preview")
        token = request.POST.get("confirmation_token", "")
        preview_age = timezone.now().timestamp() - preview.get("created_at", 0) if preview else 0
        if not preview or not token or token != preview.get("token") or preview_age > 15 * 60:
            request.session.pop("existing_tenant_import_preview", None)
            context["errors"] = [{
                "row": "Import",
                "message": "This preview has expired. Upload the CSV again to review it.",
            }]
            return render(request, "admin_portal/tenant_import.html", context)

        rows = preview.get("rows", [])
        context["preview_rows"] = rows
        context["uploaded_file_name"] = preview.get("file_name", "")
        errors = validate_current_rows(rows)
        if errors:
            request.session.pop("existing_tenant_import_preview", None)
            context["errors"] = errors
            return render(request, "admin_portal/tenant_import.html", context)

        try:
            credentials, billing_month = create_existing_tenants(rows, request.user)
        except Exception:
            logger.exception("Existing tenant CSV import failed; transaction was rolled back.")
            request.session.pop("existing_tenant_import_preview", None)
            context["errors"] = [{
                "row": "Import",
                "message": "The import could not be completed. No residents were saved. Please review the file and try again.",
            }]
            return render(request, "admin_portal/tenant_import.html", context)

        request.session.pop("existing_tenant_import_preview", None)
        email_failures = 0
        for credential in credentials:
            try:
                if not send_tenant_credentials_email(
                    tenant_email=credential["email"],
                    tenant_name=credential["name"],
                    password=credential["password"],
                ):
                    email_failures += 1
            except Exception:
                email_failures += 1
                logger.exception("Could not send imported tenant credentials email to %s", credential["email"])

        messages.success(
            request,
            f"{len(credentials)} existing resident(s) imported. "
            f"A current bill for {billing_month:%B %Y} was created for each resident.",
        )
        if email_failures:
            messages.warning(
                request,
                f"Login emails could not be sent to {email_failures} resident(s). "
                "Their accounts and leases were still created; check email delivery before sharing access.",
            )
        return redirect("admin_tenants")

    request.session.pop("existing_tenant_import_preview", None)
    if request.POST.get("action") not in {"preview", "manual_preview"}:
        context["errors"] = [{"row": "Import", "message": "Please start by reviewing a CSV file."}]
        return render(request, "admin_portal/tenant_import.html", context)

    uploaded_file = request.FILES.get("tenant_csv")
    if request.POST.get("action") == "manual_preview":
        resident_indexes = set()
        for key in request.POST.keys():
            if key.startswith("resident-"):
                parts = key.split("-", 2)
                if len(parts) == 3 and parts[1].isdigit():
                    resident_indexes.add(int(parts[1]))
        manual_rows = []
        for index in sorted(resident_indexes):
            row = {
                column: (request.POST.get(f"resident-{index}-{column}") or "").strip()
                for column in ALL_COLUMNS
            }
            if any(row.values()):
                manual_rows.append(row)
        context["manual_values"] = manual_rows or [{}]
        csv_buffer = io.StringIO(newline="")
        writer = csv.DictWriter(csv_buffer, fieldnames=ALL_COLUMNS)
        writer.writeheader()
        writer.writerows(manual_rows)
        uploaded_file = SimpleUploadedFile(
            "manual_existing_tenant.csv",
            csv_buffer.getvalue().encode("utf-8"),
            content_type="text/csv",
        )
    if uploaded_file is None:
        context["errors"] = [{"row": "File", "message": "Choose a CSV file first."}]
    elif not uploaded_file.name.lower().endswith(".csv"):
        context["errors"] = [{"row": "File", "message": "Upload a .csv file. Download the template if needed."}]
    else:
        rows, errors = parse_csv_upload(uploaded_file)
        context["errors"] = errors
        context["preview_rows"] = rows
        context["uploaded_file_name"] = uploaded_file.name
        if rows and not errors:
            token = uuid.uuid4().hex
            request.session["existing_tenant_import_preview"] = {
                "token": token,
                "rows": rows,
                "file_name": uploaded_file.name,
                "created_at": timezone.now().timestamp(),
            }
            context["preview_token"] = token

    return render(request, "admin_portal/tenant_import.html", context)


