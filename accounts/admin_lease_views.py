import logging
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Case, IntegerField, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from billing.services import cleanup_duplicate_monthly_bills_for_lease, ensure_current_month_bill_for_lease
from payments.models import ManualPayment
from rentals.models import Lease, LeaseExtensionRequest, Notification, TenantProfile
from rentals.services import review_lease_extension_request
from rentals.notification_copy import (
    move_in_payment_notification_copy,
    pending_lease_welcome_notification_copy,
)
from rentals.unit_status import sync_unit_status

from .admin_portal_forms import LeaseForm, _ordinal
from .admin_portal_views import admin_required, admin_password_verified, render_admin_password_confirm


logger = logging.getLogger(__name__)


@admin_required
def admin_lease_extension_requests(request):
    requests = LeaseExtensionRequest.objects.select_related(
        "lease__tenant", "lease__unit", "decided_by"
    ).order_by(
        Case(
            When(status=LeaseExtensionRequest.STATUS_PENDING, then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        ),
        "-submitted_at",
        "-id",
    )
    return render(request, "admin_portal/lease_extension_requests.html", {
        "extension_requests": requests,
        "pending_count": requests.filter(status=LeaseExtensionRequest.STATUS_PENDING).count(),
    })


@admin_required
@require_POST
def admin_review_lease_extension_request(request, request_id):
    try:
        review_lease_extension_request(
            request_id=request_id,
            admin_user=request.user,
            decision=request.POST.get("decision", ""),
            admin_note=request.POST.get("admin_note", ""),
        )
    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)
    else:
        messages.success(request, "Lease extension request reviewed.")
    return redirect("admin_lease_extension_requests")


def _build_cash_move_in_reference(lease) -> str:
    return f"REF-CASH-MOVEIN-{lease.id}"


def _tenant_display_name(user) -> str:
    try:
        full_name = user.tenantprofile.full_name.strip()
        if full_name:
            return full_name
    except Exception:
        pass
    return user.email


def _create_cash_move_in_notification(lease, payment):
    tenant_name = _tenant_display_name(lease.tenant)
    title, message = move_in_payment_notification_copy(
        tenant_name=tenant_name,
        amount=payment.amount,
        payment_method="cash",
        reference=payment.reference_code,
    )
    Notification.create_notification(
        title=title,
        message=message,
        notification_type="PAYMENT",
        recipient_type="ADMIN",
        related_tenant=lease.tenant,
        related_unit=lease.unit,
    )


@admin_required
def admin_create_lease(request):
    """Create a lease row linking a tenant to a unit."""
    from rentals.services import LeaseSchedulingService, send_email_via_resend

    initial = {}
    tenant_id = request.GET.get("tenant_id")
    if tenant_id:
        initial["tenant"] = tenant_id
    unit_id = request.GET.get("unit_id")
    if unit_id:
        initial["unit"] = unit_id

    form = LeaseForm(request.POST or None, initial=initial)
    schedule_preview = None

    if request.method == "POST":
        if form.is_valid():
            try:
                lease = form.save()

                try:
                    notification_title, notification_message = pending_lease_welcome_notification_copy(
                        unit=lease.unit.number,
                        security_deposit=lease.security_deposit,
                        total_move_in_cost=lease.total_move_in_cost,
                        start_date=lease.start_date.strftime("%B %d, %Y"),
                    )
                    Notification.create_tenant_notification(
                        title=notification_title,
                        message=notification_message,
                        notification_type="SYSTEM",
                        tenant_user=lease.tenant,
                        related_unit=lease.unit,
                    )
                except Exception as exc:
                    logger.exception("Failed to create welcome notification for tenant: %s", exc)

                try:
                    unit = lease.unit
                    unit.status = "AVAILABLE"
                    unit.save(update_fields=["status"])
                    logger.info("Unit %s remains AVAILABLE while lease %s is pending payment", unit.number, lease.id)
                except Exception as exc:
                    logger.exception("Failed to update unit status for lease %s: %s", lease.id, exc)

                try:
                    tenant_profile = TenantProfile.objects.get(user=lease.tenant)
                    tenant_profile.has_seen_unit_welcome = False
                    tenant_profile.save()
                    logger.info("Reset welcome popup flag for tenant %s", lease.tenant.email)
                except Exception as exc:
                    logger.exception("Failed to reset welcome popup flag for tenant %s: %s", lease.tenant.email, exc)

                try:
                    tenant_name = (
                        lease.tenant.tenantprofile.full_name
                        if hasattr(lease.tenant, "tenantprofile")
                        else lease.tenant.email
                    )
                    lease_email_sent = send_email_via_resend(
                        to_email=lease.tenant.email,
                        subject=f"[REALESTATE360+] Unit {lease.unit.number} Assigned to You",
                        message=(
                            f"Dear {tenant_name},\n\n"
                            "Your unit has been successfully assigned. Here are your lease details:\n\n"
                            f"  Unit Number:        {lease.unit.number}\n"
                            f"  Unit Type:          {lease.unit.get_unit_type_display()}\n"
                            f"  Monthly Rent:       PHP {lease.monthly_rent:,.2f}\n"
                            f"  Security Deposit:   PHP {lease.security_deposit:,.2f}\n"
                            f"  Contract Deposit:   PHP {lease.contract_deposit:,.2f} ({lease.deposit_multiplier}× monthly rent)\n"
                            f"  Parking Fee:        PHP {lease.parking_fee:,.2f}/mo\n"
                            f"  Total Move-in Due:  PHP {lease.total_move_in_cost:,.2f}\n"
                            f"  Lease Start:        {lease.start_date.strftime('%B %d, %Y')}\n"
                            f"  Rent Due:           Every {lease.due_day} of the month\n\n"
                            "Move-in Breakdown:\n"
                            f"  1st Month Rent:     PHP {lease.monthly_rent:,.2f}\n"
                            f"  + Security Deposit: PHP {lease.security_deposit:,.2f}\n"
                            f"  + Parking Fee:      PHP {lease.parking_fee:,.2f}\n"
                            f"  = Total:            PHP {lease.total_move_in_cost:,.2f}\n\n"
                            "You can log in to your tenant portal to view your bills and payment schedule.\n\n"
                            "Welcome to your new home!\n\n"
                            "REALESTATE360+ Administration"
                        ),
                    )
                    if lease_email_sent:
                        messages.info(request, f"Lease assignment email sent to {lease.tenant.email}.")
                    else:
                        messages.warning(
                            request,
                            "Lease was created, but the lease assignment email was not sent. "
                            "Check Resend configuration and delivery logs.",
                        )
                except Exception as exc:
                    logger.exception("Failed to send lease assignment email: %s", exc)

                messages.success(
                    request,
                    f"Lease created for {lease.tenant.email} - Unit {lease.unit.number}. "
                    "Status: PENDING PAYMENT. Please complete payment to activate.",
                )
                return redirect("admin_lease_payment", lease_id=lease.id)
            except Exception as exc:
                logger.exception("Error creating lease: %s", exc)
                messages.error(request, f"Error creating lease: {str(exc)}")
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        if request.GET.get("preview") == "1":
            service = LeaseSchedulingService()
            sample_data = {
                "monthly_rent": 17000,
                "advance_months": 2,
                "security_deposit": 17000,
                "start_date": date.today(),
                "due_day": 5,
            }
            schedule_preview = service.get_payment_schedule_preview(sample_data)

    back_url = reverse("admin_tenants")
    if unit_id:
        back_url = reverse("admin_unit_detail", args=[unit_id])

    return render(
        request,
        "admin_portal/lease_form.html",
        {
            "title": "Add Lease",
            "form": form,
            "back_url": back_url,
            "schedule_preview": schedule_preview,
            "gcash_name": getattr(settings, "GCASH_NAME", ""),
            "gcash_number": getattr(settings, "GCASH_NUMBER", ""),
        },
    )


@admin_required
def admin_lease_payment(request, lease_id: int):
    """Move-in payment page for pending lease."""
    from rentals.services import LeaseActivationService

    lease = get_object_or_404(
        Lease.objects.select_related("tenant", "unit"),
        id=lease_id,
    )

    if lease.status != Lease.STATUS_PENDING_PAYMENT:
        tenant_id = lease.tenant.tenantprofile.id if hasattr(lease.tenant, "tenantprofile") else lease.tenant.id
        if lease.status == Lease.STATUS_ACTIVE:
            messages.info(request, "This lease is already active. Move-in payment has already been completed.")
        else:
            messages.info(request, f"This lease is no longer awaiting move-in payment. Current status: {lease.display_status}.")
        return redirect("admin_tenant_detail", tenant_id=tenant_id)

    if request.method == "POST":
        payment_method = request.POST.get("payment_method", "")

        if payment_method == "CASH":
            admin_password = (request.POST.get("admin_password") or "").strip()
            if not request.user.check_password(admin_password):
                messages.error(request, "Admin password verification failed. Cash payment was not recorded.")
                return render(
                    request,
                    "admin_portal/lease_payment.html",
                    {
                        "title": "Lease Payment",
                        "lease": lease,
                        "total_move_in_cost": lease.total_move_in_cost,
                        "cash_reference": _build_cash_move_in_reference(lease),
                        "back_url": reverse("admin_delete_lease", args=[lease.id]) + "?next=unit",
                    },
                )
            payment_reference = _build_cash_move_in_reference(lease)
            payment = ManualPayment.objects.create(
                user=lease.tenant,
                lease=lease,
                payment_type="move_in",
                payment_method="CASH",
                amount=lease.total_move_in_cost,
                reference_code=payment_reference,
                status="PENDING",
                tenant_note="Admin-recorded face-to-face move-in payment",
                metadata={
                    "lease_id": lease.id,
                    "generated_by_admin": str(request.user.id),
                    "tenant_id": str(lease.tenant.id),
                },
            )
            success, message = LeaseActivationService.activate_lease_after_payment(
                lease_id=lease.id,
                payment_method="CASH",
                payment_reference=payment_reference,
                amount=lease.total_move_in_cost,
                existing_payment=payment,
            )
            if success:
                try:
                    _create_cash_move_in_notification(lease, payment)
                except Exception as exc:
                    logger.exception("Failed to create cash move-in notification for lease %s: %s", lease.id, exc)
                messages.success(request, f"Lease activated successfully! {message}")
                tenant_id = lease.tenant.tenantprofile.id if hasattr(lease.tenant, "tenantprofile") else lease.tenant.id
                return redirect("admin_tenant_detail", tenant_id=tenant_id)
            messages.error(request, f"Activation failed: {message}")

        elif payment_method == "GCASH":
            messages.error(request, "GCash QR is no longer available for move-in payments. Please use PayMongo or Cash instead.")
            return redirect("admin_lease_payment", lease_id=lease.id)

        elif payment_method == "PAYMONGO":
            messages.error(request, "Use the secure PayMongo checkout submission from the lease payment form.")
            return redirect("admin_lease_payment", lease_id=lease.id)

    return render(
        request,
        "admin_portal/lease_payment.html",
        {
            "title": "Lease Payment",
            "lease": lease,
            "total_move_in_cost": lease.total_move_in_cost,
            "cash_reference": _build_cash_move_in_reference(lease),
            "gcash_qr_url": getattr(settings, "GCASH_QR_URL", "/static/img/gcash_qr3.jpg"),
            "back_url": reverse("admin_delete_lease", args=[lease.id]) + "?next=unit",
        },
    )


@admin_required
def admin_edit_lease(request, lease_id: int):
    lease = get_object_or_404(Lease, pk=lease_id)
    form = LeaseForm(request.POST or None, instance=lease)
    if request.method == "POST" and form.is_valid():
        lease = form.save()
        try:
            ensure_current_month_bill_for_lease(lease)
            removed_duplicates = cleanup_duplicate_monthly_bills_for_lease(lease)
            if removed_duplicates:
                messages.info(
                    request,
                    f"Cleaned up {removed_duplicates} duplicate historical bill record{'s' if removed_duplicates != 1 else ''} for this lease.",
                )
        except Exception:
            logger.exception("ensure_current_month_bill_for_lease failed while editing lease id %s", getattr(lease, "id", None))
            messages.warning(request, "Failed to update billing rows; please regenerate bills if needed.")
        tenant_id = lease.tenant.tenantprofile.id if hasattr(lease.tenant, "tenantprofile") else lease.tenant.id
        return redirect("admin_tenant_detail", tenant_id=tenant_id)

    return render(
        request,
        "admin_portal/lease_form.html",
        {
            "title": "Edit Lease",
            "form": form,
            "lease": lease,
            "back_url": reverse("admin_tenants"),
            "schedule_preview": None,
            "gcash_name": getattr(settings, "GCASH_NAME", ""),
            "gcash_number": getattr(settings, "GCASH_NUMBER", ""),
        },
    )


@admin_required
def admin_delete_lease(request, lease_id: int):
    next_target = request.GET.get("next")
    lease = Lease.objects.select_related("unit").filter(pk=lease_id).first()
    if lease is None:
        messages.info(request, "That lease was already deleted or cancelled.")
        return redirect("admin_units" if next_target == "unit" else "admin_tenants")

    if LeaseExtensionRequest.objects.filter(lease=lease).exists():
        messages.error(request, "This lease has extension request history and cannot be deleted. Keep the contract history intact.")
        tenant_id = lease.tenant.tenantprofile.id if hasattr(lease.tenant, "tenantprofile") else lease.tenant_id
        return redirect("admin_tenant_detail", tenant_id=tenant_id)

    is_pending = lease.status == Lease.STATUS_PENDING_PAYMENT
    action_title = "Cancel Pending Lease" if is_pending else "Delete Lease"
    action_message = (
        f"Cancel the pending lease for unit {lease.unit.number}? "
        "No payment has been confirmed, and the unit will remain available."
        if is_pending
        else f"Delete lease for unit {lease.unit.number}? This cannot be undone."
    )
    back_url = reverse("admin_unit_detail", args=[lease.unit.id]) if next_target == "unit" else reverse("admin_tenants")
    post_url = reverse("admin_delete_lease", args=[lease.id])
    if next_target:
        post_url = f"{post_url}?next={next_target}"

    if request.method == "POST":
        if not admin_password_verified(request):
            return render_admin_password_confirm(
                request,
                title=action_title,
                message=action_message,
                post_url=post_url,
                back_url=back_url,
                error="Incorrect admin password. Lease was not cancelled." if is_pending else "Incorrect admin password. Lease was not deleted.",
            )
        unit = lease.unit
        unit_number = unit.number
        lease.delete()
        sync_unit_status(unit)
        if is_pending:
            messages.success(request, f"Pending lease cancelled and unit {unit_number} remains available.")
        else:
            messages.success(request, f"Lease deleted and unit {unit_number} is now available.")
        return redirect(back_url)

    return render_admin_password_confirm(
        request,
        title=action_title,
        message=action_message,
        post_url=post_url,
        back_url=back_url,
    )
