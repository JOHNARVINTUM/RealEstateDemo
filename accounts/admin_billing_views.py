from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone as dj_timezone
from django.utils import timezone
from django.db.models import Count, Q

from billing.models import MonthlyBill
from billing.services import (
    cleanup_duplicate_monthly_bills,
    create_and_send_invoice_for_paid_bill,
    duplicate_monthly_bill_cleanup_preview,
    get_or_update_monthly_bill,
    repair_inflated_unpaid_late_fees,
    set_bill_status,
)
from rentals import services as rental_services

from .admin_portal_views import admin_required, admin_password_verified, render_admin_password_confirm


def _safe_csv_value(value):
    if not isinstance(value, str):
        return value
    if value and value[0] in ("=", "+", "-", "@"):
        return f"'{value}"
    return value


def _bill_balance_amount(bill):
    if bill.total_balance > 0:
        return bill.total_balance
    if bill.status != "PAID":
        return bill.total_due
    return Decimal("0.00")


def _bill_has_remaining_balance(bill):
    return _bill_balance_amount(bill) > 0


def _bill_has_any_applied_payment(bill):
    return any(
        amount > 0
        for amount in (
            bill.rent_paid,
            bill.water_paid,
            bill.parking_paid,
            bill.maintenance_paid,
        )
    ) or bill.status == "PARTIALLY_PAID"


def _bill_month_start(bill):
    return bill.billing_month.replace(day=1)


def _bill_is_paid(bill):
    return not _bill_has_remaining_balance(bill)


def _bill_is_current_scope_outstanding(bill, scope_month):
    return _bill_month_start(bill) == scope_month and _bill_has_remaining_balance(bill)


def _bill_is_current_scope_unpaid(bill, scope_month):
    return _bill_is_current_scope_outstanding(bill, scope_month) and not _bill_has_any_applied_payment(bill)


def _bill_is_current_scope_partial(bill, scope_month):
    return _bill_is_current_scope_outstanding(bill, scope_month) and _bill_has_any_applied_payment(bill)


def _bill_is_late(bill, today):
    return bool(bill.due_date and bill.due_date < today and _bill_has_remaining_balance(bill))


def _bill_is_coming_soon(bill, current_month):
    return _bill_month_start(bill) > current_month and _bill_has_remaining_balance(bill)


def _bill_operational_state(bill, today):
    """Return the presentation state without mutating billing state."""
    if _bill_is_paid(bill):
        return "PAID"
    if _bill_is_late(bill, today):
        return "OVERDUE"
    if _bill_has_any_applied_payment(bill):
        return "PARTIAL"
    return "UNPAID"


def _operational_bill_sort_key(bill, today):
    priority = {
        "OVERDUE": 0,
        "UNPAID": 1,
        "PARTIAL": 2,
        "PAID": 3,
    }[_bill_operational_state(bill, today)]
    return (
        priority,
        bill.due_date or date.max,
        (getattr(bill.lease.unit, "number", "") or "").upper(),
        bill.pk,
    )


def _selected_scope_month(month_filter, year_filter, fallback_month):
    if month_filter and year_filter and month_filter.isdigit() and year_filter.isdigit():
        try:
            return date(int(year_filter), int(month_filter), 1)
        except ValueError:
            return fallback_month
    return fallback_month


def _filtered_admin_billing_rows(bills, *, scope_month, today, status_filter):
    # scope_month is retained for callers/tests that use the historic helper
    # signature.  `bills` is already the selected operational scope.
    operational_bills = [
        bill for bill in bills if not _bill_is_coming_soon(bill, today.replace(day=1))
    ]
    if status_filter == "UNPAID":
        filtered = [bill for bill in operational_bills if _bill_operational_state(bill, today) == "UNPAID"]
    elif status_filter == "PARTIAL":
        filtered = [bill for bill in operational_bills if _bill_operational_state(bill, today) == "PARTIAL"]
    elif status_filter == "OVERDUE":
        filtered = [bill for bill in operational_bills if _bill_operational_state(bill, today) == "OVERDUE"]
    elif status_filter == "PAID":
        filtered = [bill for bill in operational_bills if _bill_operational_state(bill, today) == "PAID"]
    else:
        filtered = operational_bills
    return sorted(filtered, key=lambda bill: _operational_bill_sort_key(bill, today))


def _refresh_bill_for_settlement_display(bill, today=None):
    if bill.status == "PAID":
        return bill
    today = today or timezone.localdate()
    if bill.billing_month.replace(day=1) > today.replace(day=1):
        return bill
    return get_or_update_monthly_bill(bill.lease, bill.billing_month, today=today)


def _settle_bill_and_invoice(bill, paid_at):
    bill = set_bill_status(bill, status="PAID", paid_at=paid_at)
    create_and_send_invoice_for_paid_bill(bill, paid_at=paid_at)
    return bill


def _prior_unpaid_bills_for_settlement(bill):
    current_month = timezone.localdate().replace(day=1)
    candidates = (
        MonthlyBill.objects.select_related("lease", "lease__tenant", "lease__tenant__tenantprofile", "lease__unit")
        .filter(
            lease=bill.lease,
            status__in=("UNPAID", "PARTIALLY_PAID"),
            billing_month__lt=current_month,
        )
        .exclude(pk=bill.pk)
        .order_by("billing_month", "id")
    )
    bills = []
    for candidate in candidates:
        if _is_unpaid_duplicate_shell(candidate):
            continue
        refreshed = _refresh_bill_for_settlement_display(candidate)
        if _bill_balance_amount(refreshed) > 0:
            bills.append(refreshed)
    return bills


def _is_unpaid_duplicate_shell(bill):
    if not (
        bill.status == "UNPAID"
        and bill.rent_paid == 0
        and bill.water_paid == 0
        and bill.parking_paid == 0
    ):
        return False
    return MonthlyBill.objects.filter(
        lease=bill.lease,
        billing_month__year=bill.billing_month.year,
        billing_month__month=bill.billing_month.month,
        status__in=("PAID", "PARTIALLY_PAID"),
    ).exclude(pk=bill.pk).exists()


def _bill_computation_rows(bills):
    rows = []
    for bill in bills:
        rows.append({
            "bill": bill,
            "month": bill.billing_month.strftime("%b %Y"),
            "rent": bill.rent_balance,
            "water": bill.water_balance,
            "parking": bill.parking_balance,
            "late_fee": bill.interest_balance,
            "balance": _bill_balance_amount(bill),
        })
    return rows


def _settlement_warning_context(bill, prior_unpaid_bills):
    selected_balance = _bill_balance_amount(bill)
    rows = _bill_computation_rows(prior_unpaid_bills)
    prior_total = sum((row["balance"] for row in rows), Decimal("0.00"))
    return {
        "bill": bill,
        "prior_bills": rows,
        "prior_total": prior_total,
        "selected_balance": selected_balance,
        "settle_all_total": selected_balance + prior_total,
        "post_url": reverse("admin_mark_bill_paid", args=[bill.id]),
        "back_url": reverse("admin_billing"),
    }


@admin_required
def admin_mark_bill_paid(request, bill_id: int):
    bill = get_object_or_404(
        MonthlyBill.objects.select_related("lease", "lease__tenant", "lease__tenant__tenantprofile", "lease__unit"),
        pk=bill_id,
    )
    bill = _refresh_bill_for_settlement_display(bill)
    prior_unpaid_bills = _prior_unpaid_bills_for_settlement(bill)
    if request.method == "POST":
        action = request.POST.get("action", "")
        paid_at = dj_timezone.now()

        if prior_unpaid_bills and action not in ("settle_all", "settle_bill"):
            return render(request, "admin_portal/billing_settle_warning.html", _settlement_warning_context(bill, prior_unpaid_bills))

        if action == "settle_bill":
            target_bill = get_object_or_404(
                MonthlyBill.objects.select_related("lease", "lease__tenant", "lease__unit"),
                pk=request.POST.get("target_bill_id"),
                lease=bill.lease,
            )
            _settle_bill_and_invoice(target_bill, paid_at)
            messages.success(request, f"{target_bill.billing_month.strftime('%B %Y')} was marked as paid.")
            return redirect("admin_mark_bill_paid", bill_id=bill.id)

        if action == "settle_all":
            for prior_bill in prior_unpaid_bills:
                _settle_bill_and_invoice(prior_bill, paid_at)
            _settle_bill_and_invoice(bill, paid_at)
            messages.success(request, f"Settled {len(prior_unpaid_bills) + 1} bill(s) for this tenant.")
            return redirect("admin_billing")

        _settle_bill_and_invoice(bill, paid_at)
        return redirect("admin_billing")
    if prior_unpaid_bills:
        return render(request, "admin_portal/billing_settle_warning.html", _settlement_warning_context(bill, prior_unpaid_bills))
    return render(request, "admin_portal/confirm.html", {
        "title": "Mark Bill Paid",
        "message": f"Mark bill {bill.id} as PAID?",
        "post_url": reverse("admin_mark_bill_paid", args=[bill.id]),
        "back_url": reverse("admin_billing"),
    })


@admin_required
def admin_mark_bill_unpaid(request, bill_id: int):
    bill = get_object_or_404(MonthlyBill, pk=bill_id)
    if request.method == "POST":
        set_bill_status(bill, status="UNPAID")
        return redirect("admin_billing")
    return render(request, "admin_portal/confirm.html", {
        "title": "Mark Bill Unpaid",
        "message": f"Mark bill {bill.id} as UNPAID?",
        "post_url": reverse("admin_mark_bill_unpaid", args=[bill.id]),
        "back_url": reverse("admin_billing"),
    })


@admin_required
def admin_repair_late_fees(request):
    if request.method == "POST":
        if request.POST.get("confirm_apply") != "yes":
            messages.error(request, "Confirm the selected repairs before applying them.")
            result = None
        else:
            selected_ids = []
            for value in request.POST.getlist("bill_ids"):
                try:
                    selected_ids.append(int(value))
                except (TypeError, ValueError):
                    continue
            if not selected_ids:
                result = None
                messages.error(request, "Select at least one eligible bill before applying repairs.")
            else:
                preview_tokens = {
                    str(bill_id): request.POST.get(f"snapshot_{bill_id}", "")
                    for bill_id in selected_ids
                }
                result = repair_inflated_unpaid_late_fees(
                    dry_run=False,
                    bill_ids=selected_ids,
                    preview_tokens=preview_tokens,
                    operator=request.user,
                )
                if result["repaired_count"]:
                    messages.success(
                        request,
                        f"Repaired {result['repaired_count']} legacy bill summary(s). "
                        f"Total reduction: PHP {result['total_reduction']:,.2f}.",
                    )
                if result["skipped_count"]:
                    messages.warning(
                        request,
                        f"{result['skipped_count']} selected bill(s) were skipped. Review the reasons below.",
                    )
        preview = repair_inflated_unpaid_late_fees(dry_run=True)
    else:
        result = None
        preview = repair_inflated_unpaid_late_fees(dry_run=True)

    return render(request, "admin_portal/billing_repair_late_fees.html", {
        "preview": preview,
        "repair_result": result,
        "post_url": reverse("admin_repair_late_fees"),
        "back_url": reverse("admin_billing"),
    })


@admin_required
def admin_cleanup_duplicate_bills(request):
    preview = duplicate_monthly_bill_cleanup_preview()
    if request.method == "POST":
        removed_count = cleanup_duplicate_monthly_bills()
        messages.success(request, f"Removed {removed_count} duplicate unpaid billing record(s).")
        return redirect("admin_billing")

    return render(request, "admin_portal/billing_cleanup_duplicates.html", {
        "preview": preview,
        "post_url": reverse("admin_cleanup_duplicate_bills"),
        "back_url": reverse("admin_billing"),
    })


@admin_required
def admin_billing_export_csv(request):
    import csv
    from calendar import month_abbr

    month_filter = request.GET.get("month", "").strip()
    year_filter = request.GET.get("year", "").strip()
    status_filter = request.GET.get("status", "").strip()

    bills = MonthlyBill.objects.select_related(
        "lease", "lease__tenant", "lease__tenant__tenantprofile", "lease__unit"
    ).order_by("-billing_month")

    if month_filter:
        bills = bills.filter(billing_month__month=month_filter)
    if year_filter:
        bills = bills.filter(billing_month__year=year_filter)
    if status_filter:
        bills = bills.filter(status=status_filter)

    filename_parts = ["billing_report"]
    if month_filter and year_filter:
        try:
            filename_parts.append(f"{month_abbr[int(month_filter)]}_{year_filter}")
        except Exception:
            pass
    elif year_filter:
        filename_parts.append(year_filter)
    filename = "_".join(filename_parts) + ".csv"

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    def peso(value):
        return f"PHP {float(value):,.2f}"

    writer = csv.writer(response)
    writer.writerow([
        "Tenant Name", "Email", "Unit", "Billing Month", "Due Date",
        "Base Rent", "Water Amount", "Interest", "Total Due",
        "Rent Paid", "Water Paid", "Total Balance",
        "Status", "Payment Reference", "Paid At",
    ])

    for b in bills:
        try:
            tp = b.lease.tenant.tenantprofile
            name = f"{tp.first_name} {tp.last_name}"
        except Exception:
            name = b.lease.tenant.email
        writer.writerow([
            _safe_csv_value(name),
            _safe_csv_value(b.lease.tenant.email),
            _safe_csv_value(b.lease.unit.number),
            b.billing_month.strftime("%B %Y"),
            b.due_date.strftime("%Y-%m-%d") if b.due_date else "",
            peso(b.base_rent),
            peso(b.water_amount),
            peso(b.interest),
            peso(b.total_due),
            peso(b.rent_paid),
            peso(b.water_paid),
            peso(b.total_balance),
            _safe_csv_value(b.get_status_display()),
            _safe_csv_value(b.payment_reference or ""),
            b.paid_at.strftime("%Y-%m-%d %H:%M") if b.paid_at else "",
        ])

    return response


@admin_required
def admin_billing_export_xlsx(request):
    from calendar import month_name
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.table import Table, TableStyleInfo

    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    month_filter = request.GET.get("month", "").strip()
    year_filter = request.GET.get("year", "").strip()
    active_tab = request.GET.get("tab", "active")
    if active_tab not in ("active", "upcoming"):
        active_tab = "active"

    today = timezone.localdate()
    current_month = today.replace(day=1)
    bills_qs = MonthlyBill.objects.select_related(
        "lease",
        "lease__unit",
        "lease__tenant",
        "lease__tenant__tenantprofile",
    ).prefetch_related("line_items")
    if q:
        for term in q.split():
            bills_qs = bills_qs.filter(
                Q(lease__tenant__email__icontains=term)
                | Q(lease__tenant__username__icontains=term)
                | Q(lease__tenant__tenantprofile__first_name__icontains=term)
                | Q(lease__tenant__tenantprofile__last_name__icontains=term)
                | Q(lease__unit__number__icontains=term)
                | Q(payment_reference__icontains=term)
            )
    if month_filter.isdigit():
        bills_qs = bills_qs.filter(billing_month__month=int(month_filter))
    if year_filter.isdigit():
        bills_qs = bills_qs.filter(billing_month__year=int(year_filter))

    bills = [
        bill
        for bill in bills_qs.order_by("-billing_month", "-id")
        if not _is_unpaid_duplicate_shell(bill)
    ]
    if active_tab == "active" and not month_filter and not year_filter:
        bills = [bill for bill in bills if _bill_month_start(bill) == current_month]

    if active_tab == "upcoming":
        bills = [bill for bill in bills if _bill_is_coming_soon(bill, current_month)]
        bills.sort(key=lambda bill: (
            _bill_month_start(bill),
            bill.due_date or date.max,
            (getattr(bill.lease.unit, "number", "") or "").upper(),
            bill.pk,
        ))
    else:
        bills = _filtered_admin_billing_rows(
            bills,
            scope_month=_selected_scope_month(month_filter, year_filter, current_month),
            today=today,
            status_filter=status_filter,
        )

    columns = [
        "Tenant Name", "Email", "Unit", "Billing Month", "Due Date",
        "Base Rent", "Water Amount", "Interest", "Total Due",
        "Rent Paid", "Water Paid", "Total Balance",
        "Status", "Payment Reference", "Paid At",
    ]
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Billing Report"
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "B11"

    navy = "233B50"
    blue = "336B87"
    pale_blue = "EAF1F6"
    light_fill = "F4F7FA"
    border_color = "D7E0E8"
    white = "FFFFFF"
    muted = "64748B"
    thin_border = Border(
        left=Side(style="thin", color=border_color),
        right=Side(style="thin", color=border_color),
        top=Side(style="thin", color=border_color),
        bottom=Side(style="thin", color=border_color),
    )

    last_col = len(columns) + 1  # Column A is a breathing-space gutter.
    sheet.merge_cells(start_row=2, start_column=2, end_row=2, end_column=last_col)
    title = sheet.cell(row=2, column=2, value="Rent & Bills | Billing Report")
    title.font = Font(name="Aptos Display", size=18, bold=True, color=navy)
    title.alignment = Alignment(vertical="center")
    sheet.row_dimensions[2].height = 32

    tab_label = "Coming Soon" if active_tab == "upcoming" else "Current Bills"
    sheet.merge_cells(start_row=3, start_column=2, end_row=3, end_column=last_col)
    subtitle = sheet.cell(row=3, column=2, value=f"{tab_label} · Exported {today:%d %b %Y}")
    subtitle.font = Font(name="Aptos", size=10, color=muted)

    if month_filter.isdigit() and 1 <= int(month_filter) <= 12 and year_filter.isdigit():
        period_label = f"{month_name[int(month_filter)]} {year_filter}"
    elif year_filter.isdigit():
        period_label = year_filter
    elif month_filter.isdigit() and 1 <= int(month_filter) <= 12:
        period_label = f"{month_name[int(month_filter)]} · All years"
    elif active_tab == "upcoming":
        period_label = "Coming Soon"
    else:
        period_label = current_month.strftime("%B %Y")

    total_due = sum((bill.total_due or Decimal("0.00") for bill in bills), Decimal("0.00"))
    total_outstanding = sum((_bill_balance_amount(bill) for bill in bills), Decimal("0.00"))
    paid_count = sum(1 for bill in bills if _bill_operational_state(bill, today) == "PAID")
    summary_cards = [
        (2, "BILLS INCLUDED", len(bills), "0"),
        (5, "TOTAL BILLED", float(total_due), '"₱"#,##0.00'),
        (8, "OUTSTANDING", float(total_outstanding), '"₱"#,##0.00'),
        (11, "PAID BILLS", paid_count, "0"),
        (14, "BILLING PERIOD", period_label, "@"),
    ]
    for start_col, label, value, number_format in summary_cards:
        end_col = min(start_col + 2, last_col)
        sheet.merge_cells(start_row=5, start_column=start_col, end_row=5, end_column=end_col)
        sheet.merge_cells(start_row=6, start_column=start_col, end_row=6, end_column=end_col)
        label_cell = sheet.cell(row=5, column=start_col, value=label)
        value_cell = sheet.cell(row=6, column=start_col, value=value)
        for row in (5, 6):
            for col in range(start_col, end_col + 1):
                cell = sheet.cell(row=row, column=col)
                cell.fill = PatternFill("solid", fgColor=pale_blue)
                cell.border = thin_border
        label_cell.font = Font(name="Aptos", size=9, bold=True, color=blue)
        value_cell.font = Font(name="Aptos Display", size=14, bold=True, color=navy)
        value_cell.number_format = number_format
        value_cell.alignment = Alignment(vertical="center")
    sheet.row_dimensions[5].height = 20
    sheet.row_dimensions[6].height = 28

    header_row = 10
    for offset, column_name in enumerate(columns, start=2):
        cell = sheet.cell(row=header_row, column=offset, value=column_name)
        cell.fill = PatternFill("solid", fgColor=navy)
        cell.font = Font(name="Aptos", size=10, bold=True, color=white)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.border = thin_border
    sheet.row_dimensions[header_row].height = 30

    money_columns = {"Base Rent", "Water Amount", "Interest", "Total Due", "Rent Paid", "Water Paid", "Total Balance"}
    for row_number, bill in enumerate(bills, start=header_row + 1):
        try:
            profile = bill.lease.tenant.tenantprofile
            tenant_name = f"{profile.first_name} {profile.last_name}".strip()
            tenant_name = tenant_name or bill.lease.tenant.email
        except Exception:
            tenant_name = bill.lease.tenant.email
        display_state = bill.billing_state
        status_label = {
            "PAID": "Paid",
            "OVERDUE": "Late",
            "DUE": "Due",
            "UPCOMING": "Upcoming",
        }.get(display_state, bill.get_status_display())
        if bill.status == "PARTIALLY_PAID" and display_state != "PAID":
            status_label = f"{status_label} · Partly paid"
        paid_at = bill.paid_at
        if paid_at and timezone.is_aware(paid_at):
            paid_at = timezone.localtime(paid_at).replace(tzinfo=None)
        values = [
            tenant_name,
            bill.lease.tenant.email,
            bill.lease.unit.number,
            bill.billing_month,
            bill.due_date,
            float(bill.base_rent or Decimal("0.00")),
            float(bill.water_amount or Decimal("0.00")),
            float(bill.interest or Decimal("0.00")),
            float(bill.total_due or Decimal("0.00")),
            float(bill.rent_paid or Decimal("0.00")),
            float(bill.water_paid or Decimal("0.00")),
            float(_bill_balance_amount(bill)),
            status_label,
            bill.payment_reference or "",
            paid_at,
        ]
        for offset, (column_name, value) in enumerate(zip(columns, values), start=2):
            cell = sheet.cell(row=row_number, column=offset, value=value)
            cell.border = thin_border
            cell.font = Font(name="Aptos", size=10, color=navy)
            cell.alignment = Alignment(vertical="center")
            if row_number % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=light_fill)
            if column_name in money_columns:
                cell.number_format = '"₱"#,##0.00;[Red]("₱"#,##0.00)'
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif column_name == "Billing Month":
                cell.number_format = "mmmm yyyy"
            elif column_name == "Due Date":
                cell.number_format = "dd mmm yyyy"
            elif column_name == "Paid At":
                cell.number_format = "dd mmm yyyy hh:mm"
            elif isinstance(value, str):
                # Keep tenant-provided text from being interpreted as an Excel formula.
                cell.data_type = "s"
        sheet.row_dimensions[row_number].height = 22

    last_row = max(header_row, header_row + len(bills))
    if bills:
        table = Table(displayName="BillingDetailTable", ref=f"B{header_row}:P{last_row}")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=False,
            showColumnStripes=False,
        )
        sheet.add_table(table)
    else:
        sheet.auto_filter.ref = f"B{header_row}:P{header_row}"
        sheet.merge_cells(start_row=11, start_column=2, end_row=11, end_column=last_col)
        empty_cell = sheet.cell(row=11, column=2, value="No billing records match the selected filters.")
        empty_cell.font = Font(name="Aptos", italic=True, color=muted)

    widths = {
        "B": 25, "C": 30, "D": 12, "E": 18, "F": 15,
        "G": 15, "H": 15, "I": 15, "J": 15, "K": 15,
        "L": 15, "M": 16, "N": 18, "O": 26, "P": 21,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    sheet.column_dimensions["A"].width = 3
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.page_setup.orientation = "landscape"
    sheet.print_title_rows = f"1:{header_row}"

    output = BytesIO()
    workbook.save(output)
    output.seek(0)

    filename_parts = ["billing_report"]
    if month_filter.isdigit() and 1 <= int(month_filter) <= 12 and year_filter.isdigit():
        filename_parts.append(f"{month_name[int(month_filter)]}_{year_filter}")
    elif year_filter.isdigit():
        filename_parts.append(year_filter)
    elif active_tab == "upcoming":
        filename_parts.append("coming_soon")
    else:
        filename_parts.append(current_month.strftime("%b_%Y"))
    filename = "_".join(filename_parts) + ".xlsx"

    response = HttpResponse(
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@admin_required
def admin_billing(request):
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    month_filter = request.GET.get("month", "").strip()
    year_filter = request.GET.get("year", "").strip()
    active_tab = request.GET.get("tab", "active")
    if active_tab not in ("active", "upcoming"):
        active_tab = "active"

    today = timezone.localdate()
    current_month = today.replace(day=1)
    scope_month = _selected_scope_month(month_filter, year_filter, current_month)

    base_qs = MonthlyBill.objects.select_related(
        "lease",
        "lease__unit",
        "lease__tenant",
        "lease__tenant__tenantprofile",
    ).prefetch_related("line_items")
    if q:
        for term in q.split():
            base_qs = base_qs.filter(
                Q(lease__tenant__email__icontains=term)
                | Q(lease__tenant__username__icontains=term)
                | Q(lease__tenant__tenantprofile__first_name__icontains=term)
                | Q(lease__tenant__tenantprofile__last_name__icontains=term)
                | Q(lease__unit__number__icontains=term)
                | Q(payment_reference__icontains=term)
            )
    if month_filter and month_filter.isdigit():
        base_qs = base_qs.filter(billing_month__month=int(month_filter))
    if year_filter and year_filter.isdigit():
        base_qs = base_qs.filter(billing_month__year=int(year_filter))

    base_bills = [bill for bill in base_qs.order_by("-billing_month", "-id") if not _is_unpaid_duplicate_shell(bill)]

    if month_filter or year_filter:
        scoped_bills = base_bills
    else:
        scoped_bills = [
            bill for bill in base_bills if _bill_month_start(bill) == current_month
        ]
    operational_bills = [
        bill for bill in scoped_bills if not _bill_is_coming_soon(bill, current_month)
    ]
    operational_states = {
        bill.id: _bill_operational_state(bill, today) for bill in operational_bills
    }
    current_bills_count = len(operational_bills)
    paid_count = sum(1 for state in operational_states.values() if state == "PAID")
    unpaid_count = sum(1 for state in operational_states.values() if state == "UNPAID")
    partial_count = sum(1 for state in operational_states.values() if state == "PARTIAL")
    overdue_count = sum(1 for state in operational_states.values() if state == "OVERDUE")
    upcoming_count = sum(1 for bill in base_bills if _bill_is_coming_soon(bill, current_month))

    if active_tab == "active":
        display_bills = _filtered_admin_billing_rows(
            scoped_bills,
            scope_month=scope_month,
            today=today,
            status_filter=status_filter,
        )
    else:
        display_bills = sorted(
            [bill for bill in base_bills if _bill_is_coming_soon(bill, current_month)],
            key=lambda bill: (
                _bill_month_start(bill),
                bill.due_date or date.max,
                (getattr(bill.lease.unit, "number", "") or "").upper(),
                bill.pk,
            ),
        )

    active_count = len(display_bills)
    paginator = Paginator(display_bills, 10)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    current_year = timezone.now().year
    month_choices = [
        (1, "January"), (2, "February"), (3, "March"), (4, "April"),
        (5, "May"), (6, "June"), (7, "July"), (8, "August"),
        (9, "September"), (10, "October"), (11, "November"), (12, "December"),
    ]
    year_choices = list(range(current_year - 3, current_year + 2))

    return render(request, "admin_portal/billing.html", {
        "page_obj": page_obj,
        "active_tab": active_tab,
        "q": q,
        "status_filter": status_filter,
        "month_filter": month_filter,
        "year_filter": year_filter,
        "month_choices": month_choices,
        "year_choices": year_choices,
        "paid_count": paid_count,
        "unpaid_count": unpaid_count,
        "overdue_count": overdue_count,
        "partial_count": partial_count,
        "upcoming_count": upcoming_count,
        "active_count": active_count,
        "current_bills_count": current_bills_count,
    })


@admin_required
def admin_delete_bill(request, bill_id: int):
    bill = get_object_or_404(MonthlyBill.objects.select_related("lease", "lease__tenant", "lease__unit"), pk=bill_id)
    if request.method == "POST":
        if not admin_password_verified(request):
            return render_admin_password_confirm(
                request,
                title="Delete Billing Record",
                message=f"Delete billing record for {bill.lease.tenant.email} / {bill.lease.unit.number} / {bill.billing_month}? Linked payment history references will be cleaned up.",
                post_url=reverse("admin_delete_bill", args=[bill.id]),
                back_url=reverse("admin_billing"),
                error="Incorrect admin password. Billing record was not deleted.",
            )
        with transaction.atomic():
            bill.delete()
        return redirect("admin_billing")
    return render_admin_password_confirm(
        request,
        title="Delete Billing Record",
        message=f"Delete billing record for {bill.lease.tenant.email} / {bill.lease.unit.number} / {bill.billing_month}? Linked payment history references will be cleaned up.",
        post_url=reverse("admin_delete_bill", args=[bill.id]),
        back_url=reverse("admin_billing"),
    )


@admin_required
def admin_send_bill_warning(request, bill_id: int):
    bill = get_object_or_404(
        MonthlyBill.objects.select_related("lease", "lease__tenant", "lease__unit"),
        pk=bill_id
    )
    tenant = bill.lease.tenant
    unit = bill.lease.unit

    try:
        tp = tenant.tenantprofile
        name = f"{tp.first_name} {tp.last_name}"
    except Exception:
        name = tenant.email

    billing_month = bill.billing_month.strftime("%B %Y")
    balance = float(bill.total_balance) if bill.total_balance else float(bill.total_due)
    due_date = bill.due_date.strftime("%B %d, %Y") if bill.due_date else "N/A"

    subject = f"[REALESTATE360+] Billing Reminder - {billing_month}"
    message = (
        f"Dear {name},\n\n"
        f"This is a friendly reminder that your bill for {billing_month} is still outstanding.\n\n"
        f"  Unit:          {unit.number}\n"
        f"  Billing Month: {billing_month}\n"
        f"  Due Date:      {due_date}\n"
        f"  Amount Due:    PHP {balance:,.2f}\n\n"
        f"Please settle your balance at your earliest convenience to avoid any penalties.\n\n"
        f"If you have already made your payment, please disregard this notice.\n\n"
        f"Thank you,\n"
        f"REALESTATE360+ Administration"
    )

    try:
        sent = rental_services.send_email_via_resend(tenant.email, subject, message)
        if not sent:
            raise RuntimeError("Resend is not configured or rejected the email.")
        messages.success(request, f"Warning email sent to {tenant.email} for {billing_month}.")
    except Exception as e:
        messages.error(request, f"Failed to send email: {e}")

    return redirect(f"{reverse('admin_billing')}?tab=active")
