import logging
import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from .admin_portal_views import admin_required
from .importers.units import apply_unit_rows, parse_csv_upload, template_csv_text, validate_current_rows


logger = logging.getLogger(__name__)


@admin_required
def admin_import_units(request):
    """Preview then add new units or update vacant units from a CSV file."""
    context = {
        "back_url": reverse("admin_units"),
        "errors": [],
        "preview_rows": [],
        "preview_token": "",
    }

    if request.method == "GET" and request.GET.get("template") == "1":
        response = HttpResponse(template_csv_text(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="units_template.csv"'
        return response

    if request.method == "GET":
        request.session.pop("unit_import_preview", None)
        return render(request, "admin_portal/unit_import.html", context)

    if request.POST.get("action") == "confirm":
        preview = request.session.get("unit_import_preview")
        token = request.POST.get("confirmation_token", "")
        preview_age = timezone.now().timestamp() - preview.get("created_at", 0) if preview else 0
        if not preview or not token or token != preview.get("token") or preview_age > 15 * 60:
            request.session.pop("unit_import_preview", None)
            context["errors"] = [{"row": "Import", "message": "This preview has expired. Upload the CSV again."}]
            return render(request, "admin_portal/unit_import.html", context)

        rows = preview.get("rows", [])
        context["preview_rows"] = rows
        errors = validate_current_rows(rows)
        if errors:
            request.session.pop("unit_import_preview", None)
            context["errors"] = errors
            return render(request, "admin_portal/unit_import.html", context)

        try:
            created_count, updated_count = apply_unit_rows(rows)
        except ValidationError as exc:
            request.session.pop("unit_import_preview", None)
            context["errors"] = [{"row": "Import", "message": message} for message in exc.messages]
            return render(request, "admin_portal/unit_import.html", context)
        except Exception:
            logger.exception("Unit CSV import failed; transaction was rolled back.")
            request.session.pop("unit_import_preview", None)
            context["errors"] = [{
                "row": "Import",
                "message": "The unit changes could not be completed. No rows were saved. Review the file and try again.",
            }]
            return render(request, "admin_portal/unit_import.html", context)

        request.session.pop("unit_import_preview", None)
        messages.success(request, f"Added {created_count} unit(s) and updated {updated_count} unit(s).")
        return redirect("admin_units")

    request.session.pop("unit_import_preview", None)
    if request.POST.get("action") != "preview":
        context["errors"] = [{"row": "Import", "message": "Start by reviewing a CSV file."}]
        return render(request, "admin_portal/unit_import.html", context)

    uploaded_file = request.FILES.get("unit_csv")
    if uploaded_file is None:
        context["errors"] = [{"row": "File", "message": "Choose a CSV file first."}]
    elif not uploaded_file.name.lower().endswith(".csv"):
        context["errors"] = [{"row": "File", "message": "Upload a .csv file. Download the template if needed."}]
    else:
        rows, errors = parse_csv_upload(uploaded_file)
        context["errors"] = errors
        context["preview_rows"] = rows
        if rows and not errors:
            token = uuid.uuid4().hex
            request.session["unit_import_preview"] = {
                "token": token,
                "rows": rows,
                "created_at": timezone.now().timestamp(),
            }
            context["preview_token"] = token

    return render(request, "admin_portal/unit_import.html", context)
