"""CSV onboarding for residents who already live in a unit."""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from billing.services import get_or_update_monthly_bill
from rentals.models import Lease, TenantProfile, Unit
from rentals.services import generate_tenant_password


REQUIRED_COLUMNS = (
    "first_name",
    "last_name",
    "email",
    "unit_number",
    "monthly_rent",
    "security_deposit",
    "start_date",
    "end_date",
    "due_day",
)
OPTIONAL_COLUMNS = ("contact_no", "motorcycle_slots", "car_slots")
ALL_COLUMNS = REQUIRED_COLUMNS + OPTIONAL_COLUMNS
MAX_UPLOAD_BYTES = 1_000_000
MAX_IMPORT_ROWS = 200


def template_csv_text() -> str:
    """Return a blank template so no sample resident can be imported by mistake."""
    return ",".join(ALL_COLUMNS) + "\r\n"


def _parse_money(raw_value: str, label: str) -> Decimal:
    cleaned = (raw_value or "").strip().replace("₱", "").replace(",", "")
    if not cleaned:
        raise ValueError(f"{label} is required.")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"{label} must be a number, such as 10350.00.") from exc
    if not value.is_finite() or value < 0:
        raise ValueError(f"{label} must be zero or more.")
    try:
        return value.quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError(f"{label} is too large or has too many decimal places.") from exc


def _parse_integer(raw_value: str, label: str, *, default: int | None = None) -> int:
    raw_value = (raw_value or "").strip()
    if not raw_value and default is not None:
        return default
    if not re.fullmatch(r"\d+", raw_value):
        raise ValueError(f"{label} must be a whole number.")
    return int(raw_value)


def _parse_date(raw_value: str, label: str) -> date:
    try:
        return date.fromisoformat((raw_value or "").strip())
    except ValueError as exc:
        raise ValueError(f"{label} must use YYYY-MM-DD format.") from exc


def parse_csv_upload(uploaded_file) -> tuple[list[dict], list[dict]]:
    """Parse and normalize the upload without saving any records or files."""
    errors: list[dict] = []
    if uploaded_file.size > MAX_UPLOAD_BYTES:
        return [], [{"row": "File", "message": "CSV files must be 1 MB or smaller."}]

    try:
        text = uploaded_file.read().decode("utf-8-sig")
    except (UnicodeDecodeError, AttributeError):
        return [], [{"row": "File", "message": "Save the spreadsheet as a UTF-8 CSV file and try again."}]

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return [], [{"row": "File", "message": "The CSV is empty or has no header row."}]

    headers = [str(header or "").strip().lower() for header in reader.fieldnames]
    if len(headers) != len(set(headers)):
        return [], [{"row": "File", "message": "The CSV contains duplicate column headings."}]
    missing = [column for column in REQUIRED_COLUMNS if column not in headers]
    if missing:
        return [], [{"row": "File", "message": f"Missing required columns: {', '.join(missing)}."}]

    raw_rows = list(reader)
    if len(raw_rows) > MAX_IMPORT_ROWS:
        return [], [{"row": "File", "message": f"Import up to {MAX_IMPORT_ROWS} residents at a time."}]
    if not raw_rows:
        return [], [{"row": "File", "message": "Add at least one resident below the header row."}]

    rows: list[dict] = []
    seen_emails: dict[str, int] = {}
    seen_units: dict[str, int] = {}
    User = get_user_model()

    for row_number, raw_row in enumerate(raw_rows, start=2):
        raw = {
            str(key or "").strip().lower(): (value or "").strip()
            for key, value in raw_row.items()
            if key is not None
        }
        try:
            from accounts.admin_portal_forms import _clean_contact_number, _clean_person_name

            first_name = _clean_person_name(raw.get("first_name", ""), label="First name")
            last_name = _clean_person_name(raw.get("last_name", ""), label="Last name")
            contact_no = _clean_contact_number(raw.get("contact_no", ""))
            email = User.validate_email_constraints(raw.get("email", ""))
            validate_email(email)
            unit_number = raw.get("unit_number", "").strip().upper()
            if not unit_number:
                raise ValueError("Unit number is required.")
            monthly_rent = _parse_money(raw.get("monthly_rent", ""), "Monthly rent")
            if monthly_rent <= 0:
                raise ValueError("Monthly rent must be greater than zero.")
            security_deposit = _parse_money(raw.get("security_deposit", ""), "Security deposit")
            start_date = _parse_date(raw.get("start_date", ""), "Start date")
            end_date = _parse_date(raw.get("end_date", ""), "End date")
            due_day = _parse_integer(raw.get("due_day", ""), "Due day")
            motorcycle_slots = _parse_integer(
                raw.get("motorcycle_slots", ""), "Motorcycle parking slots", default=0
            )
            car_slots = _parse_integer(raw.get("car_slots", ""), "Car parking slots", default=0)

            today = timezone.localdate()
            if monthly_rent > Decimal("99999999.99") or security_deposit > Decimal("99999999.99"):
                raise ValueError("Rent and deposit must each be less than ₱100,000,000.")
            if len(first_name) > 60 or len(last_name) > 60 or len(contact_no) > 30:
                raise ValueError("A name or contact number is longer than the allowed limit.")
            if due_day < 1 or due_day > 31:
                raise ValueError("Due day must be between 1 and 31.")
            if start_date > today:
                raise ValueError("Start date must be today or earlier for an existing resident.")
            if end_date < today or end_date < start_date:
                raise ValueError("End date must be today or later and after the start date.")
            if end_date.day != start_date.day:
                raise ValueError("End date must use the same day of the month as the start date.")
            if motorcycle_slots > 100 or car_slots > 100:
                raise ValueError("Parking slot counts must be 100 or fewer.")

            canonical_email = User.canonical_email_address(email)
            if canonical_email in seen_emails:
                raise ValueError(f"Email is repeated in row {seen_emails[canonical_email]}.")
            seen_emails[canonical_email] = row_number
            if unit_number in seen_units:
                raise ValueError(f"Unit is repeated in row {seen_units[unit_number]}.")
            seen_units[unit_number] = row_number

            unit = Unit.objects.filter(number__iexact=unit_number).first()
            if unit is None:
                raise ValueError(f"Unit {unit_number} was not found in the system.")
            if not unit.is_active:
                raise ValueError(f"Unit {unit_number} is inactive.")
            if unit.status != "AVAILABLE":
                raise ValueError(f"Unit {unit_number} is marked {unit.get_status_display().lower()}, not available.")
            if Lease.objects.filter(
                unit=unit,
                status__in=(Lease.STATUS_ACTIVE, Lease.STATUS_PENDING_PAYMENT),
            ).exists():
                raise ValueError(f"Unit {unit_number} already has an active or pending lease.")

            rows.append({
                "row_number": row_number,
                "first_name": first_name,
                "last_name": last_name,
                "contact_no": contact_no,
                "email": email,
                "unit_number": unit_number,
                "monthly_rent": str(monthly_rent),
                "security_deposit": str(security_deposit),
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "due_day": due_day,
                "motorcycle_slots": motorcycle_slots,
                "car_slots": car_slots,
            })
        except (ValueError, ValidationError) as exc:
            messages = exc.messages if isinstance(exc, ValidationError) else [str(exc)]
            for message in messages:
                errors.append({"row": row_number, "message": message})

    return rows, errors


def validate_current_rows(rows: list[dict]) -> list[dict]:
    """Recheck database-dependent conflicts when an admin confirms a preview."""
    User = get_user_model()
    errors: list[dict] = []
    for row in rows:
        row_number = row.get("row_number", "?")
        try:
            email = User.validate_email_constraints(row["email"])
            validate_email(email)
        except (KeyError, ValidationError) as exc:
            detail = exc.messages if isinstance(exc, ValidationError) else ["Email is missing from the preview."]
            errors.extend({"row": row_number, "message": message} for message in detail)
            continue
        unit = Unit.objects.filter(number__iexact=row.get("unit_number", "")).first()
        if unit is None:
            errors.append({"row": row_number, "message": "The selected unit no longer exists."})
            continue
        if not unit.is_active or unit.status != "AVAILABLE":
            errors.append({"row": row_number, "message": f"Unit {unit.number} is no longer available."})
            continue
        if Lease.objects.filter(
            unit=unit,
            status__in=(Lease.STATUS_ACTIVE, Lease.STATUS_PENDING_PAYMENT),
        ).exists():
            errors.append({"row": row_number, "message": f"Unit {unit.number} now has an active or pending lease."})
    return errors


def create_existing_tenants(rows: list[dict], created_by) -> tuple[list[dict], date]:
    """Create active resident leases and only their current-cycle bills atomically."""
    User = get_user_model()
    today = timezone.localdate()
    current_month = today.replace(day=1)
    credentials: list[dict] = []

    with transaction.atomic():
        for row in rows:
            # Recheck the unit and account after preview so stale previews cannot
            # overwrite a unit assigned by another admin in the meantime.
            unit = Unit.objects.select_for_update().filter(number__iexact=row["unit_number"]).first()
            if unit is None or not unit.is_active or unit.status != "AVAILABLE":
                raise ValidationError(f"Unit {row['unit_number']} is no longer available. No residents were imported.")
            if Lease.objects.filter(
                unit=unit,
                status__in=(Lease.STATUS_ACTIVE, Lease.STATUS_PENDING_PAYMENT),
            ).exists():
                raise ValidationError(f"Unit {row['unit_number']} now has an active or pending lease. No residents were imported.")

            email = User.validate_email_constraints(row["email"])
            if User.objects.filter(email__iexact=email).exists():
                raise ValidationError(f"An account for {email} already exists. No residents were imported.")

            full_name = f"{row['first_name']} {row['last_name']}".strip()
            username = User.generate_username_from_name(full_name)
            password = generate_tenant_password(row["first_name"], row["last_name"])
            user = User.objects.create_user(email=email, username=username, password=password)
            user.role = User.Role.TENANT
            user.save(update_fields=["role"])

            TenantProfile.objects.create(
                user=user,
                first_name=row["first_name"],
                last_name=row["last_name"],
                contact_no=row["contact_no"],
                has_seen_unit_welcome=True,
                send_credentials=True,
                password_change_required=False,
                created_by=created_by,
            )

            security_deposit = Decimal(row["security_deposit"])
            lease = Lease(
                tenant=user,
                unit=unit,
                monthly_rent=Decimal(row["monthly_rent"]),
                security_deposit=security_deposit,
                # A zero deposit must remain zero instead of triggering the
                # model's default deposit calculation.
                deposit_multiplier=0 if security_deposit == 0 else 2,
                due_day=int(row["due_day"]),
                start_date=date.fromisoformat(row["start_date"]),
                end_date=date.fromisoformat(row["end_date"]),
                motorcycle_slots=int(row["motorcycle_slots"]),
                car_slots=int(row["car_slots"]),
                status=Lease.STATUS_ACTIVE,
                is_active=True,
            )
            lease.save()

            unit.status = "OCCUPIED"
            unit.save(update_fields=["status"])

            # Existing residents start with a current bill. No old bills,
            # payments, move-in events, or invoices are reconstructed here.
            get_or_update_monthly_bill(lease, current_month, today=today)

            credentials.append({"email": email, "name": full_name, "password": password})

    return credentials, current_month
