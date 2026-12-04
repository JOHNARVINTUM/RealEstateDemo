from datetime import date, datetime, timedelta, timezone
import logging
import os
from urllib.parse import quote, urlencode

from django.conf import settings
from django.db.models import Sum, Q, F, ExpressionWrapper, DecimalField, Exists, OuterRef, Subquery, Count, Prefetch
from django.db.models.functions import Coalesce, TruncMonth
from django.db import transaction
from django.db.utils import OperationalError, ProgrammingError
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.urls import reverse
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_http_methods, require_GET
from django.core.paginator import Paginator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.timezone import now
import json
from django.utils import timezone
from rentals.models import Lease, Unit, UnitImage, TenantProfile, Notification, TenantRiskClassification, Room
from rentals.notification_copy import unit_created_notification_copy
from billing.models import MonthlyBill
from billing.services import ensure_bills_since_move_in, set_bill_status, approve_manual_payment, reject_manual_payment, cleanup_duplicate_monthly_bills_for_lease
from maintenance.models import MaintenanceRequest
from payments.models import ManualPayment, PaymentAccount
from water.models import WaterReading
from accounts.admin_portal_forms import _ordinal


from announcements.models import Announcement, HomepageBanner, BusinessProfile, LandingPageSection, LandingPageFeature
from rentals.services import TenantRiskService, repair_historical_move_in_payment

from .admin_portal_forms import TenantProfileForm, AnnouncementForm, HomepageBannerForm, BusinessProfileForm, LandingPageSectionForm, LandingPageFeatureForm, LeaseForm, HeroSectionForm, AboutSectionForm, ServicesSectionForm, ContactSectionForm, FooterSectionForm, PaymentAccountForm
from .admin_portal_forms import TenantProfileEditForm
from .admin_portal_forms import ComprehensiveTenantEditForm
from .views import _get_public_business_profile, _build_landing_service_cards, _build_landing_visual_features, _default_business_profile
from .ml.tenant_risk_model import load_model_metrics as load_rf_metrics, get_model_artifact_status as get_rf_artifact_status
from .admin_portal_forms import UnitForm
from rentals.models import UnitImage
from django.contrib import messages
from .decorators import admin_required, staff_or_admin_required


def admin_password_verified(request) -> bool:
    return request.user.check_password((request.POST.get("admin_password") or "").strip())


def render_admin_password_confirm(request, *, title, message, post_url, back_url, error=None, attachment=None):
    return render(
        request,
        "admin_portal/confirm.html",
        {
            "title": title,
            "message": message,
            "post_url": post_url,
            "back_url": back_url,
            "require_admin_password": True,
            "error": error,
            "attachment": attachment,
        },
    )




def _safe_homepage_banner_queryset():
    try:
        return HomepageBanner.objects.select_related("created_by").order_by("-is_active", "-updated_at", "-created_at")
    except (ProgrammingError, OperationalError):
        return HomepageBanner.objects.none()


def _safe_active_homepage_banner():
    try:
        return HomepageBanner.objects.filter(is_active=True).order_by("-updated_at", "-created_at").first()
    except (ProgrammingError, OperationalError):
        return None


def _safe_homepage_banner_count():
    try:
        return HomepageBanner.objects.count()
    except (ProgrammingError, OperationalError):
        return 0



def _safe_business_profile_queryset():
    try:
        return BusinessProfile.objects.select_related("updated_by").order_by("-is_active", "-updated_at", "-created_at")
    except (ProgrammingError, OperationalError):
        return BusinessProfile.objects.none()


def _safe_active_business_profile():
    try:
        return BusinessProfile.objects.filter(is_active=True).order_by("-updated_at", "-created_at").first()
    except (ProgrammingError, OperationalError):
        return None


def _safe_business_profile_count():
    try:
        return BusinessProfile.objects.count()
    except (ProgrammingError, OperationalError):
        return 0


def _ensure_business_profile():
    profile = _safe_active_business_profile() or _safe_business_profile_queryset().first()
    if profile:
        return profile

    defaults = _default_business_profile()
    return BusinessProfile.objects.create(
        business_name=defaults["business_name"],
        tagline=defaults["tagline"],
        about_text=defaults["about_text"],
        hero_title=defaults["hero_title"],
        hero_subtitle=defaults["hero_subtitle"],
        hero_description=defaults["hero_description"],
        hero_button_text=defaults["hero_button_text"],
        hero_button_url=defaults["hero_button_url"],
        about_title=defaults["about_title"],
        about_description=defaults["about_description"],
        services_title=defaults["services_title"],
        services_description=defaults["services_description"],
        service_1_title=defaults["service_1_title"],
        service_1_description=defaults["service_1_description"],
        service_2_title=defaults["service_2_title"],
        service_2_description=defaults["service_2_description"],
        service_3_title=defaults["service_3_title"],
        service_3_description=defaults["service_3_description"],
        contact_title=defaults["contact_title"],
        contact_description=defaults["contact_description"],
        contact_email=defaults["contact_email"],
        contact_phone=defaults["contact_phone"],
        address=defaults["address"],
        inquiry_text=defaults["inquiry_text"],
        footer_text=defaults["footer_text"],
        is_active=True,
    )


def _safe_landing_section_queryset():
    try:
        return LandingPageSection.objects.select_related("updated_by").order_by("display_order", "section_key")
    except (ProgrammingError, OperationalError):
        return LandingPageSection.objects.none()


def _safe_landing_section_count():
    try:
        return LandingPageSection.objects.count()
    except (ProgrammingError, OperationalError):
        return 0


def _safe_landing_feature_queryset():
    try:
        return LandingPageFeature.objects.select_related("updated_by").order_by("display_order", "title")
    except (ProgrammingError, OperationalError):
        return LandingPageFeature.objects.none()


def _safe_landing_feature_count():
    try:
        return LandingPageFeature.objects.count()
    except (ProgrammingError, OperationalError):
        return 0

def _get_safe_next_url(request, default_url: str) -> str:
    candidate = (request.POST.get("next") or request.GET.get("next") or "").strip()
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return default_url


def _admin_visible_units():
    active_lease_exists = Lease.objects.filter(unit_id=OuterRef('pk'), is_active=True)
    return Unit.objects.annotate(
        has_active_lease=Exists(active_lease_exists)
    ).filter(
        Q(is_active=True) |
        Q(status='MAINTENANCE') |
        Q(has_active_lease=True)
    )


def _sync_unit_active_state(unit, *, previous_status=None, previous_is_active=True):
    if unit.status == 'MAINTENANCE':
        unit.is_active = False
    elif not previous_is_active and unit.status == previous_status:
        unit.is_active = False
    else:
        unit.is_active = True


logger = logging.getLogger(__name__)


def _admin_display_unit_type(unit_type: str) -> str:
    normalized = (unit_type or "").strip().upper()
    if normalized == "1BR" or normalized == "STUDIO":
        return "1 Bedroom"
    if normalized in {"2BR", "3BR", "PENTHOUSE"}:
        return "2 Bedrooms"
    return unit_type or ""


@staff_or_admin_required
def admin_dashboard(request):
    active_leases = Lease.objects.filter(status=Lease.STATUS_ACTIVE)
    lease_counts = active_leases.aggregate(
        total_tenants=Count("tenant", distinct=True),
        occupied_units=Count("id"),
    )
    total_tenants = lease_counts["total_tenants"]
    occupied_units = lease_counts["occupied_units"]
    total_units = Unit.objects.filter(is_active=True).count()
    vacant_units = total_units - occupied_units

    today = timezone.now().date()
    current_year = today.year
    current_month = today.month
    current_month_start = today.replace(day=1)
    start_month = current_month_start
    for _ in range(11):
        start_month = (start_month - timedelta(days=1)).replace(day=1)
    next_month_start = (current_month_start + timedelta(days=32)).replace(day=1)

    expected_monthly_rent = active_leases.aggregate(total=Sum("monthly_rent"))["total"] or 0
    
    # Get expected amounts from current month's bills (all active bills)
    current_month_bills = MonthlyBill.objects.filter(
        billing_month__year=current_year,
        billing_month__month=current_month,
    )
    
    month_bill_totals = current_month_bills.aggregate(
        expected_parking=Sum("parking_fee"),
        expected_water_revenue=Sum("water_amount"),
        expected_penalties=Sum("interest"),
        rent_collected=Sum("rent_paid"),
        water_collected=Sum("water_paid"),
        parking_collected=Sum("parking_paid"),
        interest_collected=Sum("interest", filter=Q(status="PAID")),
    )
    expected_parking = month_bill_totals["expected_parking"] or 0
    expected_water_revenue = month_bill_totals["expected_water_revenue"] or 0
    expected_penalties = month_bill_totals["expected_penalties"] or 0
    rent_collected = month_bill_totals["rent_collected"] or 0
    water_collected = month_bill_totals["water_collected"] or 0
    parking_collected = month_bill_totals["parking_collected"] or 0
    interest_collected = month_bill_totals["interest_collected"] or 0
    
    # ACTUAL COLLECTED this month — use _paid fields to capture partial payments too
    # Current-month collected values already come from month_bill_totals above
    rent_collected = rent_collected
    
    water_collected = water_collected
    
    parking_collected = parking_collected
    
    # Late fees collected (from PAID bills only — interest is zeroed out on payment)
    interest_collected = interest_collected
    
    # Total money received this month
    total_collected = rent_collected + water_collected + parking_collected + interest_collected
    
    # Total expected (rent + parking since both are monthly recurring)
    expected_total_rent = expected_monthly_rent + expected_parking
    
    # Collection rate percentage (based on rent + parking collected vs expected)
    total_rent_collected = rent_collected + parking_collected
    collection_rate = (total_rent_collected / expected_total_rent * 100) if expected_total_rent > 0 else 0
    
    overdue_payments = MonthlyBill.objects.filter(status="UNPAID", due_date__lt=today).count()

    
    monthly_bill_totals = {
        (row["month_bucket"].year, row["month_bucket"].month): row["total"] or 0
        for row in MonthlyBill.objects.filter(
            billing_month__gte=start_month,
            billing_month__lt=next_month_start,
            status="PAID",
        ).annotate(
            month_bucket=TruncMonth("billing_month")
        ).values("month_bucket").annotate(
            total=Sum(
                ExpressionWrapper(
                    F("base_rent") + F("water_amount") + F("parking_fee") + F("interest"),
                    output_field=DecimalField()
                )
            )
        )
    }
    water_usage_totals = {
        (row["month_bucket"].year, row["month_bucket"].month): row["total"] or 0
        for row in WaterReading.objects.filter(
            reading_month__gte=start_month,
            reading_month__lt=next_month_start,
        ).annotate(
            month_bucket=TruncMonth("reading_month")
        ).values("month_bucket").annotate(
            total=Sum("consumption")
        )
    }
    maintenance_totals = {
        (row["month_bucket"].year, row["month_bucket"].month): row["count"] or 0
        for row in MaintenanceRequest.objects.filter(
            created_at__date__gte=start_month,
            created_at__date__lt=next_month_start,
        ).annotate(
            month_bucket=TruncMonth("created_at")
        ).values("month_bucket").annotate(
            count=Count("id")
        )
    }

    # Get monthly rental income data for the past 12 months including current month
    monthly_income_data = []
    water_usage_data = []
    maintenance_trend_data = []
    months_labels = []
    
    for i in range(12):
        # Calculate month date: current month minus i months
        if i == 0:
            # Current month
            month_date = current_month_start
        else:
            # Previous months
            # Go back i months from current month
            month_year = current_month_start.year
            month_month = current_month_start.month - i
            
            # Adjust year if month goes below 1
            while month_month <= 0:
                month_month += 12
                month_year -= 1
            
            month_date = datetime(month_year, month_month, 1).date()
        
        month_key = (month_date.year, month_date.month)
        actual_revenue = monthly_bill_totals.get(month_key, 0)
        expected_revenue = expected_monthly_rent
        
        monthly_income_data.append({
            'month': month_date.strftime('%b %Y'),
            'actual': float(actual_revenue),
            'expected': float(expected_revenue)
        })
        monthly_water_usage = water_usage_totals.get(month_key, 0)
        monthly_maintenance_count = maintenance_totals.get(month_key, 0)

        water_usage_data.append({
            'month': month_date.strftime('%b %Y'),
            'consumption': float(monthly_water_usage)
        })
        maintenance_trend_data.append({
            'month': month_date.strftime('%b %Y'),
            'count': monthly_maintenance_count
        })
        months_labels.append(month_date.strftime('%b'))
    
    # Reverse to show oldest to newest
    monthly_income_data.reverse()
    water_usage_data.reverse()
    maintenance_trend_data.reverse()
    months_labels.reverse()

    is_staff_portal = getattr(request.user, "role", "") == "STAFF"
    if is_staff_portal:
        all_notifications = Notification.objects.filter(
            recipient_type='SPECIFIC_USER',
            user=request.user,
        ).order_by('-created_at')
    else:
        all_notifications = Notification.objects.filter(
            Q(recipient_type='ADMIN') | Q(recipient_type='SPECIFIC_USER', user=request.user)
        ).order_by('-created_at')
    unread_notifications = all_notifications.filter(is_read=False)
    notifications = all_notifications[:5]
    unread_count = unread_notifications.count()

    open_maintenance_count = MaintenanceRequest.objects.filter(status="OPEN").count()
    maintenance_in_progress_count = MaintenanceRequest.objects.filter(status="IN_PROGRESS").count()
    if is_staff_portal:
        staff_requests = MaintenanceRequest.objects.filter(
            review_status="ACCEPTED",
            assigned_staff=request.user,
        )
        assigned_task_count = staff_requests.filter(status="OPEN").count()
        staff_in_progress_count = staff_requests.filter(status="IN_PROGRESS").count()
        resolved_task_count = staff_requests.filter(status="RESOLVED").count()
    else:
        assigned_task_count = open_maintenance_count
        staff_in_progress_count = maintenance_in_progress_count
        resolved_task_count = MaintenanceRequest.objects.filter(status="RESOLVED").count()
    pending_payment_reviews = ManualPayment.objects.filter(
        user__role="TENANT",
        user__is_staff=False,
        user__is_superuser=False,
        status="PENDING",
    ).exclude(
        payment_method="PAYMONGO",
        paymongo_payment_id="",
    ).count()
    pending_cash_schedules = ManualPayment.objects.filter(
        user__role="TENANT",
        user__is_staff=False,
        user__is_superuser=False,
        payment_method="CASH",
        status="PENDING",
    ).count()
    completed_water_readings = WaterReading.objects.filter(reading_month=current_month_start).values("lease_id").distinct().count()
    missing_water_readings = max(active_leases.count() - completed_water_readings, 0)

    return render(request, "admin_portal/dashboard.html", {
        "total_tenants": total_tenants,
        "total_units": total_units,
        "occupied_units": occupied_units,
        "vacant_units": max(vacant_units, 0),
        "available_units": max(vacant_units, 0),
        # New clear metrics
        "expected_monthly_rent": expected_total_rent,  # rent + parking
        "rent_collected": total_rent_collected,  # rent + parking combined for collection rate
        "base_rent_collected": rent_collected,  # just base rent for breakdown
        "collection_rate": collection_rate,
        "water_collected": water_collected,
        "parking_collected": parking_collected,
        "interest_collected": interest_collected,
        "total_collected": total_collected,
        # Keep old names for compatibility
        "total_revenue": total_collected,
        "monthly_collected": total_rent_collected,
        "overdue_payments": overdue_payments,
        "notifications": notifications,
        "unread_notifications": unread_notifications,
        "unread_count": unread_count,
        "is_staff_portal": is_staff_portal,
        "open_maintenance_count": open_maintenance_count,
        "maintenance_in_progress_count": maintenance_in_progress_count,
        "assigned_task_count": assigned_task_count,
        "staff_in_progress_count": staff_in_progress_count,
        "resolved_task_count": resolved_task_count,
        "pending_payment_reviews": pending_payment_reviews,
        "pending_cash_schedules": pending_cash_schedules,
        "missing_water_readings": missing_water_readings,
        "monthly_income_data": monthly_income_data,
        "water_usage_data": water_usage_data,
        "maintenance_trend_data": maintenance_trend_data,
        "months_labels": months_labels,
        "current_month_str": today.strftime("%Y-%m"),
    })


@admin_required
def admin_units(request):
    """Admin portal: list all units with filtering."""
    status_filter = request.GET.get('status', 'all')
    search_query = request.GET.get('search', '')
    image_prefetch = Prefetch(
        'images',
        queryset=UnitImage.objects.order_by('-is_primary', 'order', 'created_at'),
    )
    active_lease_prefetch = Prefetch(
        'lease_set',
        queryset=Lease.objects.filter(
            status__in=[Lease.STATUS_ACTIVE, Lease.STATUS_PENDING_PAYMENT]
        ).select_related('tenant__tenantprofile').order_by('-is_active', '-start_date', '-id'),
        to_attr='admin_display_leases',
    )
    
    active_lease_exists = Lease.objects.filter(
        unit_id=OuterRef('pk'),
        status=Lease.STATUS_ACTIVE,
        is_active=True,
    )

    # Handle filter logic
    if status_filter == 'MAINTENANCE':
        # Show rooms marked maintenance plus inactive occupied rooms still tied to an active lease.
        units = Unit.objects.annotate(
            has_active_lease=Exists(active_lease_exists)
        ).filter(
            Q(status='MAINTENANCE') |
            Q(is_active=False, has_active_lease=True)
        ).prefetch_related(image_prefetch, active_lease_prefetch)
    else:
        units = Unit.objects.filter(is_active=True).annotate(
            has_active_lease=Exists(active_lease_exists)
        ).prefetch_related(image_prefetch, active_lease_prefetch)
        # Filter by status
        if status_filter == 'OCCUPIED':
            units = units.filter(has_active_lease=True)
        elif status_filter == 'AVAILABLE':
            units = units.filter(has_active_lease=False).exclude(status='MAINTENANCE')
        elif status_filter != 'all':
            units = units.filter(status=status_filter)
    
    # Search functionality
    if search_query:
        units = units.filter(
            Q(number__icontains=search_query) |
            Q(unit_type__icontains=search_query) |
            Q(description__icontains=search_query)
        )
    
    from django.core.paginator import Paginator
    
    active_unit_ids = Lease.objects.filter(
        status=Lease.STATUS_ACTIVE,
        is_active=True,
    ).values("unit_id").distinct()
    total_units_count = Unit.objects.filter(is_active=True).count()
    occupied_units_count = active_unit_ids.count()
    maintenance_units_count = Unit.objects.filter(
        Q(status='MAINTENANCE') | Q(is_active=False, lease__is_active=True)
    ).distinct().count()
    available_units_count = (
        Unit.objects.filter(is_active=True)
        .exclude(id__in=active_unit_ids)
        .exclude(status='MAINTENANCE')
        .count()
    )
    
    # Pagination (6 per page)
    paginator = Paginator(units, 6)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    for unit in page_obj:
        prefetched_images = list(getattr(unit, 'images').all()) if hasattr(unit, 'images') else []
        cover_image = next((image for image in prefetched_images if image.is_primary), None)
        if cover_image is None and prefetched_images:
            cover_image = prefetched_images[0]
        unit.cover_image_url = cover_image.image.url if cover_image and cover_image.image else ""
        unit.display_unit_type = _admin_display_unit_type(unit.unit_type)
        unit.cover_image_label = ""
        if not unit.cover_image_url:
            if unit.unit_type == "1BR":
                unit.cover_image_url = "https://ezrxfodgrztlajiiilfz.supabase.co/storage/v1/object/public/unit-images/placeholders/cdd906739ed64fb78aaf8d41b078feea.jpg"
            else:
                unit.cover_image_label = unit.display_unit_type
        display_leases = getattr(unit, 'admin_display_leases', [])
        active_lease = next(
            (
                lease for lease in display_leases
                if lease.is_active or lease.status == Lease.STATUS_ACTIVE
            ),
            None,
        )
        pending_lease = next(
            (
                lease for lease in display_leases
                if lease.status == Lease.STATUS_PENDING_PAYMENT
            ),
            None,
        )
        unit.current_tenant = active_lease.tenant if active_lease else None
        unit.pending_lease = pending_lease
        unit.pending_tenant = pending_lease.tenant if pending_lease else None
        if active_lease:
            unit.display_status_label = "Occupied"
        elif pending_lease:
            unit.display_status_label = "Pending Payment"
        elif unit.status == "MAINTENANCE" or not unit.is_active:
            unit.display_status_label = "Under Maintenance"
        else:
            unit.display_status_label = "Available"
    
    return render(request, "admin_portal/units.html", {
        'page_obj': page_obj,
        'status_filter': status_filter,
        'search_query': search_query,
        'total_units': total_units_count,
        'available_units': available_units_count,
        'occupied_units': occupied_units_count,
        'maintenance_units': maintenance_units_count,
    })


@admin_required
def admin_unit_detail(request, unit_id):
    """Admin portal: view unit details."""
    unit = get_object_or_404(_admin_visible_units(), id=unit_id)
    default_back_url = reverse("admin_units")
    back_url = _get_safe_next_url(request, default_back_url)
    edit_url = f"{reverse('admin_edit_unit', args=[unit.id])}?next={quote(back_url, safe='')}"
    active_lease = (
        Lease.objects.filter(unit=unit, status=Lease.STATUS_ACTIVE, is_active=True)
        .select_related('tenant__tenantprofile')
        .order_by('-start_date', '-id')
        .first()
    )
    current_tenant = active_lease.tenant if active_lease else None
    pending_lease = (
        Lease.objects.filter(unit=unit, status=Lease.STATUS_PENDING_PAYMENT)
        .select_related('tenant__tenantprofile')
        .order_by('-start_date', '-id')
        .first()
    )
    unit_images = unit.get_all_images()
    if current_tenant:
        display_status_label = "Occupied"
    elif pending_lease:
        display_status_label = "Pending Payment"
    elif unit.status == "MAINTENANCE" or not unit.is_active:
        display_status_label = "Under Maintenance"
    else:
        display_status_label = "Available"
    unit.display_unit_type = _admin_display_unit_type(unit.unit_type)
    
    return render(request, "admin_portal/unit_detail.html", {
        'unit': unit,
        'current_tenant': current_tenant,
        'pending_lease': pending_lease,
        'pending_tenant': pending_lease.tenant if pending_lease else None,
        'display_status_label': display_status_label,
        'unit_images': unit_images,
        'amenities_list': unit.get_amenities_list(),
        'back_url': back_url,
        'edit_url': edit_url,
    })


@admin_required
def admin_create_unit(request):
    """Admin portal: create a Unit row."""
    if request.method == "POST":
        form = UnitForm(request.POST)
        
        if form.is_valid():
            try:
                unit = form.save(commit=False)
                unit.is_active = True
                unit.save()
                
                # Handle image uploads
                handle_image_uploads(request, unit)
                
                # Create real-time notification for admin
                try:
                    notification_title, notification_message = unit_created_notification_copy(
                        unit_number=unit.number,
                        unit_type=unit.get_unit_type_display(),
                    )
                    Notification.create_notification(
                        title=notification_title,
                        message=notification_message,
                        notification_type='UNIT',
                        recipient_type="ADMIN",
                        related_unit=unit
                    )
                except Exception as e:
                    logger.exception(f"Failed to create unit creation notification: {e}")
                
                messages.success(request, f'Unit {unit.number} has been created successfully!')
                return redirect("admin_units")
            except Exception as e:
                messages.error(request, f'Error creating unit: {str(e)}')
                logger.exception("Error creating unit")
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = UnitForm()

    return render(request, "admin_portal/unit_form_with_images.html", {
        "title": "Add Unit",
        "action": "Add",
        "form": form,
        "back_url": reverse("admin_units"),
    })


@admin_required
def admin_edit_unit(request, unit_id):
    """Admin portal: edit a Unit row."""
    unit = get_object_or_404(_admin_visible_units(), id=unit_id)
    default_back_url = reverse("admin_units")
    back_url = _get_safe_next_url(request, default_back_url)
    
    if request.method == "POST":
        previous_status = unit.status
        previous_is_active = unit.is_active
        form = UnitForm(request.POST, instance=unit)
        
        if form.is_valid():
            try:
                unit = form.save(commit=False)
                _sync_unit_active_state(
                    unit,
                    previous_status=previous_status,
                    previous_is_active=previous_is_active,
                )
                unit.save()
                
                # Handle image uploads and deletions
                handle_image_uploads(request, unit)
                handle_image_deletions(request, unit)

                messages.success(request, f'Unit {unit.number} has been updated successfully!')
                detail_url = f"{reverse('admin_unit_detail', args=[unit.id])}?next={quote(back_url, safe='')}"
                return redirect(detail_url)
            except Exception as e:
                messages.error(request, f'Error updating unit: {str(e)}')
                logger.exception("Error updating unit")
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = UnitForm(instance=unit)
    
    return render(request, "admin_portal/unit_form_with_images.html", {
        "title": "Edit Unit",
        "action": "Edit",
        "form": form,
        "back_url": back_url,
        "next_url": back_url,
        "unit_images": unit.get_all_images(),
        "unit": unit,
    })


@admin_required
def admin_delete_unit(request, unit_id):
    """Admin portal: delete a Unit row (soft delete)."""
    unit = get_object_or_404(Unit, id=unit_id)
    
    if request.method == "POST":
        if not admin_password_verified(request):
            return render_admin_password_confirm(
                request,
                title="Delete Unit",
                message=f"Delete unit {unit.number}? This will mark it as inactive but preserve all historical data.",
                post_url=reverse("admin_delete_unit", args=[unit.id]),
                back_url=reverse("admin_unit_detail", args=[unit.id]),
                error="Incorrect admin password. Unit deletion was not completed.",
            )
        unit.is_active = False
        unit.save()
        messages.success(request, f'Unit {unit.number} has been deleted successfully!')
        return redirect("admin_units")
    
    return render_admin_password_confirm(
        request,
        title="Delete Unit",
        message=f"Delete unit {unit.number}? This will mark it as inactive but preserve all historical data.",
        post_url=reverse("admin_delete_unit", args=[unit.id]),
        back_url=reverse("admin_unit_detail", args=[unit.id]),
    )


@admin_required
def admin_restore_unit(request, unit_id):
    """Admin portal: show a previously hidden Unit row again."""
    unit = get_object_or_404(_admin_visible_units(), id=unit_id)

    if request.method == "POST":
        unit.is_active = True
        unit.save(update_fields=["is_active"])
        messages.success(request, f'Unit {unit.number} is now visible in the room list.')

    return redirect("admin_unit_detail", unit_id=unit.id)


@admin_required
def admin_toggle_unit_status(request, unit_id):
    """Admin portal: toggle unit status."""
    unit = get_object_or_404(_admin_visible_units(), id=unit_id)
    
    if request.method == "POST":
        new_status = request.POST.get('status')
        if new_status in ['AVAILABLE', 'OCCUPIED', 'MAINTENANCE']:
            unit.status = new_status
            _sync_unit_active_state(unit)
            unit.save()
            messages.success(request, f'Unit {unit.number} status changed to {new_status}!')
        
        return redirect("admin_unit_detail", unit_id=unit.id)
    
    return redirect("admin_unit_detail", unit_id=unit.id)



@staff_or_admin_required
def admin_announcements(request):
    q = (request.GET.get("q") or "").strip()
    is_staff_portal = getattr(request.user, "role", "") == "STAFF"
    items = Announcement.objects.select_related("created_by").order_by("-created_at")
    if is_staff_portal:
        items = items.filter(is_active=True)
    if q:
        items = items.filter(Q(title__icontains=q) | Q(body__icontains=q))

    today = timezone.localdate()
    active_business_profile = None if is_staff_portal else (_safe_active_business_profile() or _safe_business_profile_queryset().first())
    active_banner = None if is_staff_portal else _safe_active_homepage_banner()
    context = {
        "items": items,
        "q": q,
        "total_count": items.count(),
        "active_count": items.filter(is_active=True).count(),
        "this_month_count": items.filter(created_at__year=today.year, created_at__month=today.month).count(),
        "active_business_profile": active_business_profile,
        "active_banner": active_banner,
        "is_staff_portal": is_staff_portal,
    }
    return render(request, "admin_portal/announcements.html", context)


@admin_required
def admin_edit_announcement(request, ann_id: int):
    ann = get_object_or_404(Announcement, pk=ann_id)
    form = AnnouncementForm(request.POST or None, instance=ann)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.uploaded_by = request.user
        obj.save()
        return redirect("admin_announcements")
    recent_items = Announcement.objects.all().order_by("-created_at")[:3]
    return render(request, "admin_portal/announcement_form.html", {
        "title": "Edit Announcement",
        "form": form,
        "ann": ann,
        "recent_items": recent_items,
        "back_url": reverse("admin_announcements"),
    })


@admin_required
def admin_delete_announcement(request, ann_id: int):
    ann = get_object_or_404(Announcement, pk=ann_id)
    if request.method == "POST":
        if not admin_password_verified(request):
            return render_admin_password_confirm(
                request,
                title="Delete Announcement",
                message=f"Delete announcement {ann.title}?",
                post_url=reverse("admin_delete_announcement", args=[ann.id]),
                back_url=reverse("admin_announcements"),
                error="Incorrect admin password. Announcement deletion was not completed.",
            )
        ann.delete()
        return redirect("admin_announcements")
    return render_admin_password_confirm(
        request,
        title="Delete Announcement",
        message=f"Delete announcement {ann.title}?",
        post_url=reverse("admin_delete_announcement", args=[ann.id]),
        back_url=reverse("admin_announcements"),
    )




@admin_required
def admin_landing_sections(request):
    messages.info(request, "Landing sections now live inside the preview-based Landing Page Editor.")
    return redirect("admin_business_profile")


@admin_required
def admin_create_landing_section(request):
    messages.info(request, "Landing sections are now managed from the Landing Page Editor.")
    return redirect("admin_business_profile")


@admin_required
def admin_edit_landing_section(request, section_id: int):
    messages.info(request, "Landing sections are now managed from the Landing Page Editor.")
    return redirect("admin_business_profile")


@admin_required
def admin_delete_landing_section(request, section_id: int):
    messages.info(request, "Legacy landing sections are hidden from the current CMS flow.")
    return redirect("admin_business_profile")


@admin_required
def admin_landing_features(request):
    messages.info(request, "Feature cards now live inside the preview-based Landing Page Editor.")
    return redirect("admin_business_profile")


@admin_required
def admin_create_landing_feature(request):
    messages.info(request, "Feature cards are now managed from the Landing Page Editor.")
    return redirect("admin_business_profile")


@admin_required
def admin_edit_landing_feature(request, feature_id: int):
    messages.info(request, "Feature cards are now managed from the Landing Page Editor.")
    return redirect("admin_business_profile")


@admin_required
def admin_delete_landing_feature(request, feature_id: int):
    messages.info(request, "Legacy feature cards are hidden from the current CMS flow.")
    return redirect("admin_business_profile")


def _build_landing_editor_context():
    preview_profile = _get_public_business_profile()
    landing_service_cards = _build_landing_service_cards(preview_profile)
    active_banner = _safe_active_homepage_banner()
    return {
        "business_profile": preview_profile,
        "active_banner": active_banner,
        "landing_service_cards": landing_service_cards,
        "landing_visual_features": _build_landing_visual_features(preview_profile, landing_service_cards),
        "cms_preview": True,
        "landing_editor_urls": {
            "banner": reverse("admin_edit_landing_banner") if active_banner else reverse("admin_create_landing_banner"),
            "hero": reverse("admin_edit_landing_hero"),
            "about": reverse("admin_edit_landing_about"),
            "services": reverse("admin_edit_landing_services"),
            "contact": reverse("admin_edit_landing_contact"),
            "footer": reverse("admin_edit_landing_footer"),
        },
    }


def _render_landing_section_editor(request, *, title, section_name, form_class, success_message, subtitle=""):
    profile = _ensure_business_profile()
    form = form_class(request.POST or None, request.FILES or None, instance=profile)

    if request.method == "POST" and form.is_valid():
        form.save(user=request.user)
        messages.success(request, success_message)
        return redirect("admin_business_profile")

    return render(request, "admin_portal/landing_editor_section_form.html", {
        "title": title,
        "section_name": section_name,
        "subtitle": subtitle,
        "form": form,
        "back_url": reverse("admin_business_profile"),
        "profile": profile,
    })


@admin_required
def admin_business_profile(request):
    profile = _ensure_business_profile()
    context = _build_landing_editor_context()
    context.update({
        "title": "Landing Page Editor",
        "profile": profile,
        "banner_count": _safe_homepage_banner_count(),
        "profile_count": _safe_business_profile_count(),
    })
    return render(request, "admin_portal/landing_editor.html", context)


@admin_required
def admin_homepage_banners(request):
    messages.info(request, "Homepage banners are now edited from the Landing Page Editor preview.")
    return redirect("admin_business_profile")


@admin_required
def admin_create_landing_banner(request):
    form = HomepageBannerForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        form.save(user=request.user)
        messages.success(request, "Homepage banner saved successfully.")
        return redirect("admin_business_profile")

    return render(request, "admin_portal/landing_editor_section_form.html", {
        "title": "Edit Homepage Banner",
        "section_name": "Homepage Banner",
        "subtitle": "Control the optional banner strip above the hero section.",
        "form": form,
        "back_url": reverse("admin_business_profile"),
        "banner_preview": _safe_active_homepage_banner(),
    })


@admin_required
def admin_edit_landing_banner(request):
    banner = _safe_active_homepage_banner() or _safe_homepage_banner_queryset().first()
    creating = banner is None

    form = HomepageBannerForm(request.POST or None, instance=banner)
    if request.method == "POST" and form.is_valid():
        form.save(user=request.user)
        messages.success(request, "Homepage banner saved successfully." if creating else "Homepage banner updated successfully.")
        return redirect("admin_business_profile")

    return render(request, "admin_portal/landing_editor_section_form.html", {
        "title": "Create Homepage Banner" if creating else "Edit Homepage Banner",
        "section_name": "Homepage Banner",
        "subtitle": "Control the optional banner strip above the hero section.",
        "form": form,
        "back_url": reverse("admin_business_profile"),
        "banner_preview": banner,
    })


@admin_required
def admin_edit_landing_hero(request):
    return _render_landing_section_editor(
        request,
        title="Edit Hero Section",
        section_name="Hero Section",
        subtitle="Update the main headline, supporting copy, button label, and hero image. The button always opens the About section.",
        form_class=HeroSectionForm,
        success_message="Hero section updated successfully.",
    )


@admin_required
def admin_edit_landing_about(request):
    return _render_landing_section_editor(
        request,
        title="Edit About Section",
        section_name="About Section",
        subtitle="Update the about section title, description, and feature image.",
        form_class=AboutSectionForm,
        success_message="About section updated successfully.",
    )


@admin_required
def admin_edit_landing_services(request):
    return _render_landing_section_editor(
        request,
        title="Edit Services Section",
        section_name="Services Section",
        subtitle="Update the services heading and the three fixed service cards.",
        form_class=ServicesSectionForm,
        success_message="Services section updated successfully.",
    )


@admin_required
def admin_edit_landing_contact(request):
    return _render_landing_section_editor(
        request,
        title="Edit Contact Section",
        section_name="Contact Section",
        subtitle="Update the contact heading, description, and contact details shown publicly.",
        form_class=ContactSectionForm,
        success_message="Contact section updated successfully.",
    )


@admin_required
def admin_information(request):
    """Manage public contact details and tenant payment accounts in one CMS area."""
    profile = _ensure_business_profile()
    contact_form = ContactSectionForm(request.POST or None, instance=profile)

    if request.method == "POST" and contact_form.is_valid():
        contact_form.save(user=request.user)
        messages.success(request, "Admin contact information updated successfully.")
        return redirect("admin_information")

    return render(request, "admin_portal/admin_information.html", {
        "contact_form": contact_form,
        "profile": profile,
        "payment_accounts": PaymentAccount.objects.order_by("display_order", "id"),
        "enabled_payment_accounts": PaymentAccount.objects.filter(is_enabled=True).order_by("display_order", "id"),
    })


@admin_required
def admin_create_payment_account(request):
    form = PaymentAccountForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Payment account added successfully.")
        return redirect("admin_information")
    return render(request, "admin_portal/payment_account_form.html", {
        "form": form,
        "title": "Add Payment Account",
        "back_url": reverse("admin_information"),
    })


@admin_required
def admin_edit_payment_account(request, account_id: int):
    account = get_object_or_404(PaymentAccount, pk=account_id)
    form = PaymentAccountForm(request.POST or None, request.FILES or None, instance=account)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Payment account updated successfully.")
        return redirect("admin_information")
    return render(request, "admin_portal/payment_account_form.html", {
        "form": form,
        "title": "Edit Payment Account",
        "account": account,
        "back_url": reverse("admin_information"),
    })


@admin_required
@require_http_methods(["POST"])
def admin_delete_payment_account(request, account_id: int):
    account = get_object_or_404(PaymentAccount, pk=account_id)
    account.delete()
    messages.success(request, "Payment account removed successfully.")
    return redirect("admin_information")


@admin_required
def admin_edit_landing_footer(request):
    return _render_landing_section_editor(
        request,
        title="Edit Footer Section",
        section_name="Footer Section",
        subtitle="Update the footer brand line and supporting identity text.",
        form_class=FooterSectionForm,
        success_message="Footer section updated successfully.",
    )


@admin_required
def admin_create_homepage_banner(request):
    form = HomepageBannerForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        form.save(user=request.user)
        messages.success(request, "Homepage banner saved successfully.")
        return redirect("admin_homepage_banners")

    recent_items = _safe_homepage_banner_queryset()[:3]
    return render(request, "admin_portal/homepage_banner_form.html", {
        "title": "Create Homepage Banner",
        "form": form,
        "recent_items": recent_items,
        "back_url": reverse("admin_homepage_banners"),
    })


@admin_required
def admin_edit_homepage_banner(request, banner_id: int):
    banner = get_object_or_404(HomepageBanner, pk=banner_id)
    form = HomepageBannerForm(request.POST or None, instance=banner)

    if request.method == "POST" and form.is_valid():
        form.save(user=request.user)
        messages.success(request, "Homepage banner updated successfully.")
        return redirect("admin_homepage_banners")

    recent_items = _safe_homepage_banner_queryset()[:3]
    return render(request, "admin_portal/homepage_banner_form.html", {
        "title": "Edit Homepage Banner",
        "form": form,
        "banner": banner,
        "recent_items": recent_items,
        "back_url": reverse("admin_homepage_banners"),
    })


@admin_required
def admin_delete_homepage_banner(request, banner_id: int):
    banner = get_object_or_404(HomepageBanner, pk=banner_id)
    if request.method == "POST":
        if not admin_password_verified(request):
            return render_admin_password_confirm(
                request,
                title="Delete Homepage Banner",
                message=f"Delete homepage banner {banner.title}?",
                post_url=reverse("admin_delete_homepage_banner", args=[banner.id]),
                back_url=reverse("admin_homepage_banners"),
                error="Incorrect admin password. Homepage banner deletion was not completed.",
            )
        banner.delete()
        messages.success(request, "Homepage banner deleted successfully.")
        return redirect("admin_homepage_banners")
    return render_admin_password_confirm(
        request,
        title="Delete Homepage Banner",
        message=f"Delete homepage banner {banner.title}?",
        post_url=reverse("admin_delete_homepage_banner", args=[banner.id]),
        back_url=reverse("admin_homepage_banners"),
    )


@admin_required
def admin_create_announcement(request):
    form = AnnouncementForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        form.save(user=request.user)  # uses your custom save(user=...)
        return redirect("admin_announcements")

    recent_items = Announcement.objects.all().order_by("-created_at")[:3]
    return render(request, "admin_portal/announcement_form.html", {
        "title": "Create Announcement",
        "form": form,
        "recent_items": recent_items,
        "back_url": reverse("admin_announcements"),
    })


@admin_required
def admin_tenant_risk(request):
    q = (request.GET.get("q") or "").strip()
    risk = (request.GET.get("risk") or "").strip().upper()
    sort = (request.GET.get("sort") or "score_desc").strip() or "score_desc"

    qs = TenantRiskClassification.objects.select_related("tenant", "tenant__tenantprofile").filter(tenant__tenantprofile__isnull=False)
    if q:
        qs = qs.filter(
            Q(tenant__email__icontains=q)
            | Q(tenant__tenantprofile__first_name__icontains=q)
            | Q(tenant__tenantprofile__last_name__icontains=q)
        )
    if risk in {"LOW", "MEDIUM", "HIGH"}:
        qs = qs.filter(rf_risk_level=risk)

    if sort == "score_asc":
        qs = qs.order_by("payment_score", "tenant__email")
    else:
        sort = "score_desc"
        qs = qs.order_by("-payment_score", "tenant__email")

    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(request.GET.get("page") or 1)

    base_qs = TenantRiskClassification.objects.filter(tenant__tenantprofile__isnull=False)
    context = {
        "page_obj": page_obj,
        "q": q,
        "risk": risk,
        "sort": sort,
        "total_tenants": base_qs.count(),
        "low_risk_count": base_qs.filter(rf_risk_level="LOW").count(),
        "medium_risk_count": base_qs.filter(rf_risk_level="MEDIUM").count(),
        "high_risk_count": base_qs.filter(rf_risk_level="HIGH").count(),
        "new_tenant_count": base_qs.filter(is_new_tenant=True).count(),
        "rf_metrics": load_rf_metrics(),
        "rf_artifact_status": get_rf_artifact_status(),
    }
    return render(request, "admin_portal/tenant_risk.html", context)


@admin_required
def admin_update_tenant_risks(request):
    if request.method != "POST":
        return redirect("admin_tenant_risk")

    q = (request.POST.get("q") or "").strip()
    risk = (request.POST.get("risk") or "").strip().upper()
    sort = (request.POST.get("sort") or "score_desc").strip() or "score_desc"

    qs = TenantRiskClassification.objects.select_related("tenant", "tenant__tenantprofile").filter(tenant__tenantprofile__isnull=False)
    if q:
        qs = qs.filter(
            Q(tenant__email__icontains=q)
            | Q(tenant__tenantprofile__first_name__icontains=q)
            | Q(tenant__tenantprofile__last_name__icontains=q)
        )
    if risk in {"LOW", "MEDIUM", "HIGH"}:
        qs = qs.filter(rf_risk_level=risk)

    updated = 0
    for classification in qs.filter(Q(rf_risk_level="") | Q(rf_risk_level__isnull=True)):
        TenantRiskService.update_tenant_risk_classification(classification.tenant)
        updated += 1

    messages.success(request, f"Refreshed Random Forest outputs for {updated} tenant profile(s).")
    params = urlencode({k: v for k, v in {"q": q, "risk": risk, "sort": sort}.items() if v})
    target = reverse("admin_tenant_risk")
    if params:
        target = f"{target}?{params}"
    return redirect(target)


@admin_required
@require_http_methods(["GET"])
def api_get_unit_data(request, unit_number):
    """
    API endpoint to get unit data for automatic price population.
    Requires admin authentication.
    """
    try:
        unit = Unit.objects.get(number=unit_number.upper(), is_active=True)
        data = {
            'success': True,
            'unit': {
                'id': unit.id,
                'number': unit.number,
                'unit_type': unit.unit_type,
                'floor_level': unit.floor_level,
                'monthly_rent': str(unit.monthly_rent),
                'status': unit.status,
                'description': unit.description or '',
                'amenities': unit.amenities or ''
            }
        }
        return JsonResponse(data)
    except Unit.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': f'Unit {unit_number} not found'
        }, status=404)
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


@admin_required
@require_http_methods(["GET"])
def api_get_unit_data_by_id(request, unit_id):
    """
    API endpoint to get unit data by ID for lease forms.
    Requires admin authentication.
    """
    try:
        unit = Unit.objects.get(id=unit_id, is_active=True)
        data = {
            'success': True,
            'unit': {
                'id': unit.id,
                'number': unit.number,
                'unit_type': unit.unit_type,
                'floor_level': unit.floor_level,
                'monthly_rent': str(unit.monthly_rent),
                'status': unit.status,
                'description': unit.description or '',
                'amenities': unit.amenities or ''
            }
        }
        return JsonResponse(data)
    except Unit.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': f'Unit with ID {unit_id} not found'
        }, status=404)
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


@admin_required
def admin_rooms(request):
    """Admin portal: list all rooms with filtering."""
    status_filter = request.GET.get('status', 'all')
    search_query = request.GET.get('search', '')
    
    rooms = Room.objects.all()
    
    # Filter by status
    if status_filter != 'all':
        rooms = rooms.filter(status=status_filter)
    
    # Search functionality
    if search_query:
        rooms = rooms.filter(
            Q(name__icontains=search_query) |
            Q(description__icontains=search_query)
        )
    
    # Get statistics
    total_rooms = rooms.count()
    available_rooms = rooms.filter(status='AVAILABLE').count()
    occupied_rooms = rooms.filter(status='OCCUPIED').count()
    maintenance_rooms = rooms.filter(status='MAINTENANCE').count()
    
    # Pagination
    paginator = Paginator(rooms, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    return render(request, "admin_portal/rooms.html", {
        'page_obj': page_obj,
        'status_filter': status_filter,
        'search_query': search_query,
        'total_rooms': total_rooms,
        'available_rooms': available_rooms,
        'occupied_rooms': occupied_rooms,
        'maintenance_rooms': maintenance_rooms,
    })


@admin_required
def admin_room_detail(request, room_id):
    """Admin portal: view room details."""
    room = get_object_or_404(Room, id=room_id)
    
    return render(request, "admin_portal/room_detail.html", {
        'room': room,
    })


def handle_image_uploads(request, unit):
    """Handle image uploads for a unit"""
    # Get uploaded files directly from request.FILES
    images = request.FILES.getlist('images')
    
    for i, image_file in enumerate(images):
        if image_file:
            # Get caption from form data
            caption_key = f'image_caption_{i}'
            caption = request.POST.get(caption_key, '')
            
            # Check if this should be primary image
            primary_image_value = request.POST.get('primary_image')
            is_primary = primary_image_value == f'new_{i}'
            
            # Create UnitImage instance
            unit_image = UnitImage(
                unit=unit,
                image=image_file,
                caption=caption,
                is_primary=is_primary,
                order=i
            )
            unit_image.save()


def handle_image_deletions(request, unit):
    """Handle image deletions for a unit"""
    deleted_images = request.POST.get('deleted_images', '')
    if deleted_images:
        deleted_image_ids = [int(id_str) for id_str in deleted_images.split(',') if id_str.strip().isdigit()]
        
        # Delete the specified images
        UnitImage.objects.filter(id__in=deleted_image_ids, unit=unit).delete()
    
    # Handle caption updates for existing images
    for key, value in request.POST.items():
        if key.startswith('caption_') and value:
            try:
                image_id = int(key.replace('caption_', ''))
                unit_image = UnitImage.objects.get(id=image_id, unit=unit)
                unit_image.caption = value
                unit_image.save()
            except (ValueError, UnitImage.DoesNotExist):
                continue
    
    # Handle primary image selection
    primary_image_id = request.POST.get('primary_image')
    if primary_image_id:
        try:
            # Remove primary flag from all images
            UnitImage.objects.filter(unit=unit).update(is_primary=False)
            
            # Set primary flag on selected image
            unit_image = UnitImage.objects.get(id=int(primary_image_id), unit=unit)
            unit_image.is_primary = True
            unit_image.save()
        except (ValueError, UnitImage.DoesNotExist):
            pass



