"""Preview and apply safe CSV additions or updates for property units."""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from rentals.models import Lease, Unit


TEMPLATE_COLUMNS = (
    "unit_number",
    "unit_type",
    "floor_level",
    "size_sqm",
    "monthly_rent",
    "description",
    "amenities",
)
CREATE_REQUIRED_COLUMNS = ("unit_type", "floor_level", "size_sqm", "monthly_rent")
MAX_UPLOAD_BYTES = 1_000_000
MAX_IMPORT_ROWS = 200
LEASE_BLOCKING_STATUSES = (Lease.STATUS_ACTIVE, Lease.STATUS_PENDING_PAYMENT)


def template_csv_text() -> str:
    return ",".join(TEMPLATE_COLUMNS) + "\r\n"


def _parse_decimal(value: str, label: str, max_value: Decimal) -> str:
    cleaned = (value or "").strip().replace("₱", "").replace(",", "")
    try:
        amount = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"{label} must be a number.") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError(f"{label} must be greater than zero.")
    if amount > max_value:
        raise ValueError(f"{label} is larger than the system allows.")
    try:
        normalized = amount.quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError(f"{label} has too many decimal places.") from exc
    if normalized != amount:
        raise ValueError(f"{label} can have no more than two decimal places.")
    return str(normalized)


def _parse_row(raw: dict, row_number: int) -> dict:
    unit_number = (raw.get("unit_number") or "").strip().upper()
    if not unit_number:
        raise ValueError("Unit number is required.")
    if len(unit_number) > 10:
        raise ValueError("Unit number must be 10 characters or fewer.")

    unit_type = (raw.get("unit_type") or "").strip().upper()
    floor_level = (raw.get("floor_level") or "").strip()
    size_sqm = (raw.get("size_sqm") or "").strip()
    monthly_rent = (raw.get("monthly_rent") or "").strip()
    description = (raw.get("description") or "").strip()
    amenities = (raw.get("amenities") or "").strip()

    unit = Unit.objects.filter(number__iexact=unit_number).first()
    operation = "UPDATE" if unit else "CREATE"

    if unit is None:
        missing = [
            field for field, value in (
                ("unit_type", unit_type),
                ("floor_level", floor_level),
                ("size_sqm", size_sqm),
                ("monthly_rent", monthly_rent),
            ) if not value
        ]
        if missing:
            raise ValueError(f"New units also need: {', '.join(missing)}.")
    else:
        if not unit.is_active:
            raise ValueError("This unit is inactive. Restore it from the Units page before updating it.")
        if unit.status in ("OCCUPIED", "RESERVED"):
            raise ValueError(f"This unit is marked {unit.get_status_display().lower()} and cannot be bulk updated.")
        if Lease.objects.filter(unit=unit, status__in=LEASE_BLOCKING_STATUSES).exists():
            raise ValueError("This unit has an active or pending lease and cannot be bulk updated.")
        if not any((unit_type, floor_level, size_sqm, monthly_rent, description, amenities)):
            raise ValueError("Enter at least one detail to update for this existing unit.")

    if unit_type and unit_type not in dict(Unit.UNIT_TYPES):
        allowed = ", ".join(value for value, _label in Unit.UNIT_TYPES)
        raise ValueError(f"Unit type must be one of: {allowed}.")
    if floor_level:
        if not re.fullmatch(r"\d+", floor_level) or int(floor_level) > 65535:
            raise ValueError("Floor level must be a whole number from 0 to 65535.")
        floor_level = int(floor_level)
    else:
        floor_level = None

    if size_sqm:
        size_sqm = _parse_decimal(size_sqm, "Unit size", Decimal("999999.99"))
    if monthly_rent:
        monthly_rent = _parse_decimal(monthly_rent, "Monthly rent", Decimal("99999999.99"))

    return {
        "row_number": row_number,
        "operation": operation,
        "unit_number": unit_number,
        "existing_unit_id": unit.pk if unit else None,
        "existing_snapshot": _unit_snapshot(unit) if unit else None,
        "unit_type": unit_type,
        "floor_level": floor_level,
        "size_sqm": size_sqm,
        "monthly_rent": monthly_rent,
        "description": description,
        "amenities": amenities,
    }


def _unit_snapshot(unit: Unit) -> dict:
    return {
        "unit_type": unit.unit_type,
        "floor_level": unit.floor_level,
        "size_sqm": str(unit.size_sqm),
        "monthly_rent": str(unit.monthly_rent),
        "description": unit.description,
        "amenities": unit.amenities,
        "status": unit.status,
        "is_active": unit.is_active,
    }


def parse_csv_upload(uploaded_file) -> tuple[list[dict], list[dict]]:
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
    if "unit_number" not in headers:
        return [], [{"row": "File", "message": "The CSV must include a unit_number column."}]

    raw_rows = list(reader)
    if not raw_rows:
        return [], [{"row": "File", "message": "Add at least one unit below the header row."}]
    if len(raw_rows) > MAX_IMPORT_ROWS:
        return [], [{"row": "File", "message": f"Import up to {MAX_IMPORT_ROWS} units at a time."}]

    rows = []
    errors = []
    seen_units = set()
    for row_number, raw_row in enumerate(raw_rows, start=2):
        raw = {
            str(key or "").strip().lower(): (value or "").strip()
            for key, value in raw_row.items()
            if key is not None
        }
        unit_key = (raw.get("unit_number") or "").strip().upper()
        if unit_key in seen_units:
            errors.append({"row": row_number, "message": "This unit number appears more than once in the file."})
            continue
        seen_units.add(unit_key)
        try:
            rows.append(_parse_row(raw, row_number))
        except (ValueError, ValidationError) as exc:
            error_messages = exc.messages if isinstance(exc, ValidationError) else [str(exc)]
            errors.extend({"row": row_number, "message": message} for message in error_messages)
    return rows, errors


def validate_current_rows(rows: list[dict]) -> list[dict]:
    """Recheck create/update classification and lease safety at confirmation."""
    errors = []
    for row in rows:
        unit = Unit.objects.filter(number__iexact=row.get("unit_number", "")).first()
        if row.get("operation") == "CREATE":
            if unit:
                errors.append({"row": row.get("row_number", "?"), "message": "This unit number was added after the preview. Review the CSV again."})
            continue
        if unit is None:
            errors.append({"row": row.get("row_number", "?"), "message": "This unit was removed after the preview. Review the CSV again."})
            continue
        if unit.pk != row.get("existing_unit_id") or _unit_snapshot(unit) != row.get("existing_snapshot"):
            errors.append({"row": row.get("row_number", "?"), "message": "This unit changed after the preview. Review the CSV again."})
            continue
        if not unit.is_active or unit.status in ("OCCUPIED", "RESERVED"):
            errors.append({"row": row.get("row_number", "?"), "message": f"Unit {unit.number} can no longer be bulk updated."})
            continue
        if Lease.objects.filter(unit=unit, status__in=LEASE_BLOCKING_STATUSES).exists():
            errors.append({"row": row.get("row_number", "?"), "message": f"Unit {unit.number} now has an active or pending lease."})
    return errors


def apply_unit_rows(rows: list[dict]) -> tuple[int, int]:
    created_count = 0
    updated_count = 0
    with transaction.atomic():
        for row in rows:
            unit = Unit.objects.select_for_update().filter(number__iexact=row["unit_number"]).first()
            if row["operation"] == "CREATE":
                if unit:
                    raise ValidationError(f"Unit {row['unit_number']} was just created. No rows were saved; review the file again.")
                Unit.objects.create(
                    number=row["unit_number"],
                    unit_type=row["unit_type"],
                    floor_level=row["floor_level"],
                    size_sqm=Decimal(row["size_sqm"]),
                    monthly_rent=Decimal(row["monthly_rent"]),
                    status="AVAILABLE",
                    is_active=True,
                    description=row["description"],
                    amenities=row["amenities"],
                )
                created_count += 1
                continue

            if unit is None or not unit.is_active or unit.status in ("OCCUPIED", "RESERVED"):
                raise ValidationError(f"Unit {row['unit_number']} can no longer be updated. No rows were saved.")
            if unit.pk != row.get("existing_unit_id") or _unit_snapshot(unit) != row.get("existing_snapshot"):
                raise ValidationError(f"Unit {row['unit_number']} changed after the preview. No rows were saved.")
            if Lease.objects.filter(unit=unit, status__in=LEASE_BLOCKING_STATUSES).exists():
                raise ValidationError(f"Unit {row['unit_number']} now has an active or pending lease. No rows were saved.")

            changed = False
            if row["unit_type"]:
                unit.unit_type = row["unit_type"]
                changed = True
            if row["floor_level"] is not None:
                unit.floor_level = int(row["floor_level"])
                changed = True
            if row["size_sqm"]:
                unit.size_sqm = Decimal(row["size_sqm"])
                changed = True
            if row["monthly_rent"]:
                unit.monthly_rent = Decimal(row["monthly_rent"])
                changed = True
            if row["description"]:
                unit.description = row["description"]
                changed = True
            if row["amenities"]:
                unit.amenities = row["amenities"]
                changed = True
            if changed:
                unit.save()
                updated_count += 1

    return created_count, updated_count
