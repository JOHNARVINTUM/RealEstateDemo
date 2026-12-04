from datetime import datetime
from decimal import Decimal
from uuid import uuid4
import logging

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST
from django.contrib import messages
from django.core.exceptions import ValidationError

from accounts.decorators import tenant_required
from accounts.admin_portal_views import admin_required
from billing.models import MonthlyBill
from billing.services import parse_bill_ids, resolve_tenant_payment_selection
from .models import ManualPayment, PaymentAccount, validate_payment_proof_upload
from .paymongo import retrieve_checkout_session
logger = logging.getLogger(__name__)

from .paymongo_workflow import (
    build_paymongo_checkout_metadata,
    build_paymongo_success_url,
    create_f2f_cash_payment_request,
    create_paymongo_checkout_session_or_error,
    get_paymongo_admin_success_context,
    get_paymongo_session_updates,
    get_recent_pending_manual_payment,
    get_pending_paymongo_payment,
    parse_paymongo_webhook_payload,
    process_paymongo_webhook_payload,
    validate_paymongo_webhook_request,
    upsert_pending_paymongo_checkout_payment,
    render_paymongo_tenant_success,
)
from .scheduling import OFFICE_HOURS_LABEL, f2f_time_slots, is_office_schedule
from rentals.models import Lease, Notification
from rentals.notification_copy import (
    cash_payment_scheduled_notification_copy,
    payment_submitted_notification_copy,
)

MAX_ADVANCE_PAYMENT_MONTHS = 6


def _notification_tenant_name(user):
    profile = getattr(user, "tenantprofile", None)
    return profile.full_name.strip() if profile and profile.full_name.strip() else user.email


def _selected_bills_for_tenant(user, raw_bill_ids):
    bill_ids = parse_bill_ids(raw_bill_ids)
    if not bill_ids:
        return [], bill_ids

    bill_map = {
        bill.id: bill
        for bill in MonthlyBill.objects.filter(pk__in=bill_ids, lease__tenant=user)
    }
    ordered_bills = [bill_map[bill_id] for bill_id in bill_ids if bill_id in bill_map]
    return ordered_bills, bill_ids


def _validate_advance_payment_selection(user, raw_bill_ids):
    bills, requested_ids = _selected_bills_for_tenant(user, raw_bill_ids)
    if not requested_ids:
        return 'No valid billing months were selected for this payment.'

    if len(bills) != len(requested_ids):
        return 'Some selected billing months are invalid or no longer available. Please refresh the payment preview and try again.'

    covered_months = {
        (bill.billing_month.year, bill.billing_month.month)
        for bill in bills
        if bill.billing_month
    }
    if len(covered_months) > MAX_ADVANCE_PAYMENT_MONTHS:
        return f'Advance payments are currently limited to {MAX_ADVANCE_PAYMENT_MONTHS} months per transaction. Please split longer payments into smaller batches.'

    return None


def _resolve_tenant_payment_selection_or_error(user, bill_ids, payment_type):
    selection_error = _validate_advance_payment_selection(user, bill_ids)
    if selection_error:
        return None, selection_error
    try:
        return resolve_tenant_payment_selection(user, bill_ids, payment_type), None
    except ValidationError as exc:
        return None, "; ".join(exc.messages)


def _f2f_cash_context(**overrides):
    context = {
        "office_time_slots": f2f_time_slots(),
        "office_hours_label": OFFICE_HOURS_LABEL,
        "back_url": reverse("tenant_pay_advance"),
    }
    context.update(overrides)
    return context


def _checkout_request_value(request, key, default=""):
    if request.method == "POST":
        return request.POST.get(key, default)
    return request.GET.get(key, default)


def _payment_handoff_context(request):
    """Build a payment handoff from tenant-owned bills, never a posted total."""
    raw_bill_ids = _checkout_request_value(request, "bill_ids", "")
    requested_payment_type = _checkout_request_value(request, "payment_type", "full")
    resolved_selection, selection_error = _resolve_tenant_payment_selection_or_error(
        request.user, raw_bill_ids, requested_payment_type
    )
    if selection_error:
        return None, selection_error

    bill_ids, payment_type, amount_to_pay = resolved_selection
    return {
        "amount_to_pay": amount_to_pay,
        "bill_ids": bill_ids,
        "payment_type": payment_type,
    }, None


def _manual_gcash_submission(request):
    return request.method == "POST" and "reference_code" in request.POST


def _manual_transfer_context(payment_method, **overrides):
    """Keep transfer pages in the selected payment-method context on errors."""
    context = {
        "gcash_number": getattr(settings, "GCASH_NUMBER", "09XX-XXX-XXXX"),
        "gcash_name": getattr(settings, "GCASH_NAME", "STA. MARIA REALTY"),
        "payment_accounts": PaymentAccount.objects.filter(
            method=payment_method,
            is_enabled=True,
        ).order_by("display_order", "id"),
        "payment_method": payment_method,
        "back_url": reverse("tenant_pay_advance"),
    }
    context.update(overrides)
    return context


def _f2f_schedule_submission(request):
    return request.method == "POST" and any(
        key in request.POST
        for key in ["preferred_date", "preferred_time", "tenant_note"]
    )


def _manual_transfer_payment(request, *, payment_method):
    if _manual_gcash_submission(request):
        # 1. Catch ALL the data submitted by the form (including the hidden fields)
        reference_code = (request.POST.get("reference_code") or "").strip()
        bill_ids = request.POST.get("bill_ids", "")
        payment_type = request.POST.get("payment_type", "full")
        resolved_selection, selection_error = _resolve_tenant_payment_selection_or_error(
            request.user, bill_ids, payment_type
        )
        if selection_error:
            return render(request, "payments/manual_gcash.html", _manual_transfer_context(
                payment_method,
                error=selection_error,
                amount_to_pay=Decimal("0.00"),
                bill_ids=bill_ids,
                payment_type=payment_type,
            ))
        bill_ids, payment_type, amount_to_pay = resolved_selection

        # 2. Handle missing reference code
        if not reference_code:
            return render(request, "payments/manual_gcash.html", _manual_transfer_context(
                payment_method,
                error=f"{payment_method.title()} reference number is required.",
                amount_to_pay=amount_to_pay,
                bill_ids=bill_ids,
                payment_type=payment_type,
            ))

        payment_proof = request.FILES.get('payment_proof')
        if not payment_proof:
            return render(request, "payments/manual_gcash.html", _manual_transfer_context(
                payment_method,
                error="Upload a payment receipt or screenshot before submitting.",
                amount_to_pay=amount_to_pay,
                bill_ids=bill_ids,
                payment_type=payment_type,
            ))
        try:
            validate_payment_proof_upload(payment_proof)
        except ValidationError as exc:
            return render(request, "payments/manual_gcash.html", _manual_transfer_context(
                payment_method,
                error='; '.join(exc.messages),
                amount_to_pay=amount_to_pay,
                bill_ids=bill_ids,
                payment_type=payment_type,
            ))

        # Persist only server-derived bill IDs, payment type, and amount.

        # Prevent duplicate submissions (same user + bills within 2 minutes)
        if get_recent_pending_manual_payment(
            user=request.user,
            bill_ids=bill_ids,
            payment_methods=[payment_method],
        ):
            messages.info(request, "You already have a pending payment for these bills. Please wait for admin verification.")
            return redirect("tenant_dashboard")

        payment = ManualPayment.objects.create(
            user=request.user,
            reference_code=reference_code,
            bill_ids=bill_ids,  # This stops the NOT NULL IntegrityError
            payment_type=payment_type,
            amount=amount_to_pay,
            payment_method=payment_method,
            payment_proof=payment_proof,
        )
        
        # Create real-time notification for admin about new payment
        try:
            # Build the approval URL for the notification
            from django.urls import reverse
            approval_url = reverse('admin_payments')
            
            notification_title, notification_message = payment_submitted_notification_copy(
                tenant_name=_notification_tenant_name(request.user),
                amount=amount_to_pay,
                method="GCash" if payment_method == "GCASH" else "bank transfer",
                reference=reference_code,
            )
            notification = Notification.create_notification(
                title=notification_title,
                message=notification_message,
                notification_type='PAYMENT',
                recipient_type='ADMIN',
                related_tenant=request.user
            )
        except Exception as e:
            # Don't block payment submission if notification fails
            logger.exception(f"Failed to create payment notification: {e}")
        
        messages.success(request, "Payment submitted! Please wait for admin verification.")
        return redirect("tenant_dashboard")

    # Initial handoff from the payment preview can arrive via GET or POST.
    handoff_context, selection_error = _payment_handoff_context(request)
    if selection_error:
        messages.error(request, selection_error)
        return redirect("tenant_pay_advance")

    return render(request, "payments/manual_gcash.html", _manual_transfer_context(
        payment_method,
        **handoff_context,
    ))


@tenant_required
@require_http_methods(["GET", "POST"])
def manual_gcash_payment(request):
    return _manual_transfer_payment(request, payment_method=PaymentAccount.METHOD_GCASH)


@tenant_required
@require_http_methods(["GET", "POST"])
def manual_bank_transfer_payment(request):
    return _manual_transfer_payment(request, payment_method=PaymentAccount.METHOD_BANK)


@tenant_required
@require_http_methods(["GET", "POST"])
def f2f_cash_payment(request):
    """Face-to-Face cash payment scheduling view."""
    if _f2f_schedule_submission(request):
        bill_ids = request.POST.get("bill_ids", "")
        payment_type = request.POST.get("payment_type", "full")
        preferred_date = request.POST.get("preferred_date", "")
        preferred_time = request.POST.get("preferred_time", "")
        tenant_note = request.POST.get("tenant_note", "").strip()
        resolved_selection, selection_error = _resolve_tenant_payment_selection_or_error(
            request.user, bill_ids, payment_type
        )
        if selection_error:
            return render(request, "payments/f2f_cash.html", _f2f_cash_context(
                error=selection_error,
                amount_to_pay=Decimal("0.00"),
                bill_ids=bill_ids,
                payment_type=payment_type,
                preferred_date=preferred_date,
                preferred_time=preferred_time,
                tenant_note=tenant_note,
            ))
        bill_ids, payment_type, amount_to_pay = resolved_selection

        # Validate required fields
        if not preferred_date:
            return render(request, "payments/f2f_cash.html", _f2f_cash_context(
                error="Please select a preferred date for the cash payment.",
                amount_to_pay=amount_to_pay,
                bill_ids=bill_ids,
                payment_type=payment_type,
                preferred_date=preferred_date,
                preferred_time=preferred_time,
                tenant_note=tenant_note,
            ))

        # Parse date and time
        parsed_date = None
        parsed_time = None
        try:
            if preferred_date:
                parsed_date = datetime.strptime(preferred_date, "%Y-%m-%d").date()
            if preferred_time:
                parsed_time = datetime.strptime(preferred_time, "%H:%M").time()
        except ValueError:
            return render(request, "payments/f2f_cash.html", _f2f_cash_context(
                error="Invalid date or time format.",
                amount_to_pay=amount_to_pay,
                bill_ids=bill_ids,
                payment_type=payment_type,
                preferred_date=preferred_date,
                preferred_time=preferred_time,
                tenant_note=tenant_note,
            ))

        is_valid_schedule, schedule_error = is_office_schedule(parsed_date, parsed_time)
        if not is_valid_schedule:
            return render(request, "payments/f2f_cash.html", _f2f_cash_context(
                error=schedule_error,
                amount_to_pay=amount_to_pay,
                bill_ids=bill_ids,
                payment_type=payment_type,
                preferred_date=preferred_date,
                preferred_time=preferred_time,
                tenant_note=tenant_note,
            ))

        payment, duplicate_reason = create_f2f_cash_payment_request(
            user=request.user,
            amount=amount_to_pay,
            bill_ids=bill_ids,
            payment_type=payment_type,
            preferred_date=parsed_date,
            preferred_time=parsed_time,
            tenant_note=tenant_note,
        )
        if duplicate_reason == "duplicate":
            messages.info(request, "You already have a pending cash payment for these bills. Please wait for admin confirmation.")
            return redirect("tenant_dashboard")

        # Create notification for admin
        try:
            schedule_info = parsed_date.strftime("%b %d, %Y") if parsed_date else "To be confirmed"
            if parsed_time:
                schedule_info += f" at {parsed_time.strftime('%I:%M %p')}"
            notification_title, notification_message = cash_payment_scheduled_notification_copy(
                tenant_name=_notification_tenant_name(request.user),
                amount=payment.amount,
                schedule=schedule_info.strip(),
                reference=payment.reference_code,
            )
            Notification.create_notification(
                title=notification_title,
                message=notification_message,
                notification_type='PAYMENT',
                recipient_type='ADMIN',
                related_tenant=request.user
            )
        except Exception as e:
            import logging
            logging.exception(f"Failed to create F2F notification: {e}")

        messages.success(request, "Cash payment request submitted! Please wait for admin to confirm your schedule.")
        return redirect("tenant_dashboard")

    # Initial handoff from the payment preview can arrive via GET or POST.
    handoff_context, selection_error = _payment_handoff_context(request)
    if selection_error:
        messages.error(request, selection_error)
        return redirect("tenant_pay_advance")

    return render(request, "payments/f2f_cash.html", _f2f_cash_context(**handoff_context))


# ─────────────────────────────────────────────────────────────────────────────
# PayMongo Checkout Views
# ─────────────────────────────────────────────────────────────────────────────

@tenant_required
@require_POST
def paymongo_checkout(request):
    """
    Create a PayMongo Checkout Session and redirect tenant to the hosted page.
    The bill selection is resolved server-side before a checkout is created.
    """
    bill_ids = request.POST.get("bill_ids", "")
    payment_type = request.POST.get("payment_type", "full")
    resolved_selection, selection_error = _resolve_tenant_payment_selection_or_error(
        request.user, bill_ids, payment_type
    )
    if selection_error:
        messages.error(request, selection_error)
        return redirect("tenant_pay_advance")
    bill_ids, payment_type, amount = resolved_selection

    # Build description
    type_label = {"full": "Full Payment", "rent_only": "Monthly Rent", "water_only": "Water Only", "maintenance_only": "Maintenance Charge Only"}.get(payment_type, "Payment")
    description = f"REALESTATE360+ {type_label} - {request.user.email}"

    # Build cancel URL (success URL needs session ID, built after creation)
    base_url = request.build_absolute_uri("/")[:-1]  # e.g. http://localhost:8000
    # Add cancelled flag so we can detect when user returns without paying
    cancel_url = base_url + reverse("tenant_pay_advance") + "?cancelled=1"

    checkout_token = uuid4().hex
    metadata = build_paymongo_checkout_metadata(
        user=request.user,
        bill_ids=bill_ids,
        payment_type=payment_type,
        amount=amount,
        extra={"checkout_token": checkout_token},
    )

    # Use a stable checkout token in the success URL so production does not guess the latest pending payment.
    placeholder_success = build_paymongo_success_url(base_url, checkout_token=checkout_token)

    result, error_message = create_paymongo_checkout_session_or_error(
        amount=amount,
        description=description,
        metadata=metadata,
        success_url=placeholder_success,
        cancel_url=cancel_url,
    )

    if error_message:
        messages.error(request, error_message)
        if "not configured" in error_message.lower():
            logger.error("PayMongo attempted but API keys not configured in settings/.env")
        return redirect("tenant_pay_advance")

    payment = upsert_pending_paymongo_checkout_payment(
        user=request.user,
        bill_ids=bill_ids,
        payment_type=payment_type,
        amount=amount,
        checkout_session_id=result["checkout_session_id"],
        checkout_url=result["checkout_url"],
        metadata=metadata,
    )

    # Redirect tenant to PayMongo's hosted checkout page
    return redirect(result["checkout_url"])


@login_required
def paymongo_success(request):
    """
    Landing page after successful PayMongo checkout.
    Finds the most recent PENDING PayMongo payment for this user,
    polls the session to confirm, and auto-approves.
    Redirects admin users to admin success page, tenants to tenant success page.
    """
    # Check if admin user
    is_admin = getattr(request.user, "role", "") == "ADMIN" or request.user.is_superuser
    
    session_id = request.GET.get("session_id", "").strip()
    checkout_token = request.GET.get("checkout_token", "").strip()
    payment = get_pending_paymongo_payment(request.user, session_id, checkout_token=checkout_token)

    if not payment:
        if is_admin:
            messages.info(request, "Payment received. The lease will be activated shortly.")
            return redirect("admin_dashboard")
        else:
            messages.info(request, "Payment received. Your bills will be updated shortly.")
            return redirect("tenant_dashboard")

    session_id = payment.checkout_session_id

    session_data = retrieve_checkout_session(session_id)
    payment_approved = get_paymongo_session_updates(payment, session_data)
    
    # For admin users, render admin success page with tenant welcome
    if is_admin:
        return render(request, "admin_portal/paymongo_success.html", get_paymongo_admin_success_context(payment))

    return render_paymongo_tenant_success(request, payment, payment_approved)


@admin_required
@require_POST
def admin_paymongo_checkout_generate(request):
    """
    Simple admin endpoint to generate PayMongo checkout for move-in.
    Creates payment record and checkout session, then redirects to PayMongo.
    """
    lease_id = request.POST.get("lease_id", "")
    lease = Lease.objects.select_related("tenant").filter(
        pk=lease_id,
        status=Lease.STATUS_PENDING_PAYMENT,
    ).first()

    if not lease or not lease.tenant:
        messages.error(request, "A tenant lease is required before generating a move-in checkout.")
        return redirect("admin_dashboard")

    tenant_user = lease.tenant
    amount = Decimal(lease.total_move_in_cost).quantize(Decimal("0.01"))
    if amount <= 0:
        messages.error(request, "This lease has no outstanding move-in balance.")
        return redirect("admin_lease_payment", lease_id=lease.id)

    base_url = request.build_absolute_uri("/")[:-1]

    # Set cancel URL to admin lease payment page if lease_id provided, else admin dashboard
    if lease_id:
        cancel_url = base_url + reverse("admin_lease_payment", args=[lease_id])
    else:
        cancel_url = base_url + reverse("admin_dashboard")

    checkout_token = uuid4().hex
    metadata = build_paymongo_checkout_metadata(
        user=tenant_user,
        bill_ids="",
        payment_type="move_in",
        amount=amount,
        extra={
            "generated_by_admin": str(request.user.id),
            "tenant_id": str(tenant_user.id),
            "lease_id": str(lease.id),
            "checkout_token": checkout_token,
        },
    )

    result, error_message = create_paymongo_checkout_session_or_error(
        amount=amount,
        description="REALESTATE360+ Move-in Payment",
        metadata=metadata,
        success_url=build_paymongo_success_url(base_url, checkout_token=checkout_token),
        cancel_url=cancel_url,
    )

    if error_message:
        messages.error(request, error_message)
        return redirect("admin_dashboard")

    # Create payment record with PENDING status
    payment = ManualPayment.objects.create(
        user=tenant_user,
        lease=lease,
        payment_type="move_in",
        payment_method="PAYMONGO",
        amount=amount,
        reference_code=f"REF-PM-{result['checkout_session_id'][-8:].upper()}",
        checkout_session_id=result["checkout_session_id"],
        checkout_url=result["checkout_url"],
        status="PENDING",
        tenant_note=f"Admin-generated checkout for move-in payment",
        metadata=metadata,
    )

    logger.info(
        "Admin %s generated PayMongo checkout %s for tenant %s amount %s",
        request.user.id,
        payment.id,
        tenant_user.id,
        amount,
    )

    # Redirect to PayMongo for payment
    return redirect(result["checkout_url"])


@csrf_exempt
@require_POST
def paymongo_webhook(request):
    """
    Webhook endpoint for PayMongo events.
    Handles checkout_session.payment.paid event.
    Auto-approves the payment and notifies admin.
    
    Security: Verifies PayMongo signature before processing.
    """
    payload_body = request.body
    signature_header = request.headers.get('Paymongo-Signature', '')
    webhook_secret = getattr(settings, 'PAYMONGO_WEBHOOK_SECRET', '')

    signature_error = validate_paymongo_webhook_request(
        payload_body,
        signature_header,
        webhook_secret,
        settings.IS_PRODUCTION,
    )
    if signature_error:
        return signature_error

    payload, payload_error = parse_paymongo_webhook_payload(request)
    if payload_error:
        return payload_error

    return process_paymongo_webhook_payload(payload)

