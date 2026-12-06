import os

from django.core.exceptions import ValidationError
from django.db import models
from PIL import Image, UnidentifiedImageError


def get_payment_proof_storage():
    from rentals.storage import get_user_files_storage
    return get_user_files_storage()


def get_payment_account_qr_storage():
    from rentals.storage import get_payment_account_qr_storage
    return get_payment_account_qr_storage()


def validate_payment_proof_upload(uploaded_file):
    if not uploaded_file:
        return uploaded_file

    max_size = 10 * 1024 * 1024
    allowed_extensions = {'.pdf', '.png', '.jpg', '.jpeg'}
    extension = os.path.splitext(uploaded_file.name or '')[1].lower()
    if uploaded_file.size > max_size:
        raise ValidationError('Payment proof must be 10MB or smaller.')
    if extension not in allowed_extensions:
        raise ValidationError('Payment proof must be a PDF, PNG, or JPG image.')

    header = uploaded_file.read(8192)
    uploaded_file.seek(0)
    content_type = (getattr(uploaded_file, 'content_type', '') or '').lower()
    allowed_content_types = {
        '.pdf': {'application/pdf', 'application/x-pdf'},
        '.png': {'image/png'},
        '.jpg': {'image/jpeg', 'image/jpg', 'image/pjpeg'},
        '.jpeg': {'image/jpeg', 'image/jpg', 'image/pjpeg'},
    }
    generic_content_types = {'', 'application/octet-stream', 'binary/octet-stream'}
    if content_type not in generic_content_types | allowed_content_types[extension]:
        raise ValidationError('Payment proof must be a PDF, PNG, or JPG image.')
    if extension == '.pdf' and not header.startswith(b'%PDF-'):
        raise ValidationError('Payment proof must be a valid PDF, PNG, or JPG image.')
    if extension in {'.png', '.jpg', '.jpeg'}:
        try:
            with Image.open(uploaded_file) as image:
                detected_format = image.format
                image.verify()
            expected_format = 'PNG' if extension == '.png' else 'JPEG'
            if detected_format != expected_format:
                raise ValidationError('Payment proof must be a valid PDF, PNG, or JPG image.')
        except (UnidentifiedImageError, OSError, SyntaxError):
            raise ValidationError('Payment proof must be a valid PDF, PNG, or JPG image.')
        finally:
            uploaded_file.seek(0)
    return uploaded_file
from django.conf import settings


def normalize_reference_code(value):
    value = (value or "").strip()
    if not value:
        return ""
    if value.upper().startswith("REF-"):
        return value
    return f"REF-{value}"


class ManualPayment(models.Model):
    STATUS_CHOICES = [
        ("PENDING", "PENDING"),
        ("APPROVED", "APPROVED"),
        ("REJECTED", "REJECTED"),
    ]
    
    PAYMENT_TYPE_CHOICES = [
        ("full", "Full Payment"),
        ("rent_only", "Monthly Rent"),
        ("water_only", "Water Only"),
        ("maintenance_only", "Maintenance Charge Only"),
        ("move_in", "Move-in Payment"),
    ]

    PAYMENT_METHOD_CHOICES = [
        ("GCASH", "GCash QR"),
        ("BANK", "Bank Transfer"),
        ("CASH", "Face-to-Face Cash"),
        ("PAYMONGO", "PayMongo Checkout"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    # A move-in payment is attached to its contract when it is confirmed.  It
    # intentionally remains nullable for historical and non-move-in records.
    lease = models.ForeignKey(
        "rentals.Lease",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="move_in_payments",
    )
    reference_code = models.CharField(max_length=80, blank=True, default="")
    
    # ADDED: This reconnects your Python code to the database column!
    # We use a CharField because we are passing a comma-separated string like "27,28"
    bill_ids = models.CharField(max_length=255, default="")
    
    # NEW: Track payment type for partial payments
    payment_type = models.CharField(max_length=20, choices=PAYMENT_TYPE_CHOICES, default="full")
    payment_method = models.CharField(max_length=10, choices=PAYMENT_METHOD_CHOICES, default="GCASH")
    
    # Store the actual payment amount
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    
    # Face-to-Face cash payment scheduling (optional)
    preferred_date = models.DateField(null=True, blank=True)
    preferred_time = models.TimeField(null=True, blank=True)
    tenant_note = models.TextField(blank=True, default="")
    payment_proof = models.FileField(
        upload_to='payment_proofs/',
        storage=get_payment_proof_storage(),
        validators=[validate_payment_proof_upload],
        blank=True,
        default='',
        help_text='Tenant-uploaded payment receipt or screenshot.',
    )

    # Schedule confirmation for F2F payments
    schedule_confirmed = models.BooleanField(default=False, help_text="Admin has confirmed the F2F appointment time")
    schedule_admin_note = models.TextField(blank=True, default="", help_text="Latest admin note for F2F schedule changes")

    # PayMongo Checkout fields
    checkout_session_id = models.CharField(max_length=100, blank=True, default="")
    checkout_url = models.URLField(max_length=500, blank=True, default="")
    paymongo_payment_id = models.CharField(max_length=100, blank=True, default="")
    paid_via = models.CharField(max_length=30, blank=True, default="", help_text="Actual method used in PayMongo (gcash, card, grab_pay, etc.)")
    metadata = models.JSONField(default=dict, blank=True, help_text="Store PayMongo metadata including lease_id, payment_type, etc.")

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="PENDING")
    rejection_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["user", "status", "created_at"],
                name="pay_user_stat_created_idx",
            ),
            models.Index(
                fields=["status", "payment_method", "created_at"],
                name="pay_stat_method_created_idx",
            ),
            models.Index(
                fields=["created_at"],
                name="pay_created_idx",
            ),
            models.Index(
                fields=["payment_method", "created_at"],
                name="pay_method_created_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        self.reference_code = normalize_reference_code(self.reference_code)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user.email} - {self.payment_method} - ₱{self.amount} ({self.status})"


class PaymentAccount(models.Model):
    METHOD_GCASH = 'GCASH'
    METHOD_BANK = 'BANK'
    METHOD_CHOICES = [
        (METHOD_GCASH, 'GCash'),
        (METHOD_BANK, 'Bank Transfer'),
    ]

    method = models.CharField(max_length=10, choices=METHOD_CHOICES)
    label = models.CharField(max_length=100)
    account_name = models.CharField(max_length=150)
    account_number = models.CharField(max_length=100)
    bank_name = models.CharField(max_length=150, blank=True, default='')
    qr_code = models.ImageField(
        upload_to='payment_accounts/',
        storage=get_payment_account_qr_storage(),
        blank=True,
        null=True,
    )
    instructions = models.TextField(blank=True, default='')
    is_enabled = models.BooleanField(default=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['display_order', 'id']
        indexes = [models.Index(fields=['method', 'is_enabled', 'display_order'])]

    def __str__(self):
        return f'{self.get_method_display()} - {self.label}'
