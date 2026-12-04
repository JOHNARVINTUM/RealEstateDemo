from django.contrib import admin
from .models import ManualPayment, PaymentAccount
from billing.services import approve_manual_payment

@admin.register(ManualPayment)
class ManualPaymentAdmin(admin.ModelAdmin):
    list_display = ("user", "payment_method", "amount", "payment_type", "status", "created_at")
    list_filter = ("status", "payment_method", "payment_type", "created_at")
    search_fields = ("user__email", "reference_code", "bill_ids")
    ordering = ("-created_at",)
    list_select_related = ("user",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.status == "APPROVED":
            approve_manual_payment(obj)


@admin.register(PaymentAccount)
class PaymentAccountAdmin(admin.ModelAdmin):
    list_display = ('label', 'method', 'account_name', 'account_number', 'is_enabled', 'display_order')
    list_filter = ('method', 'is_enabled')
    search_fields = ('label', 'account_name', 'account_number', 'bank_name')
    ordering = ('display_order', 'id')
