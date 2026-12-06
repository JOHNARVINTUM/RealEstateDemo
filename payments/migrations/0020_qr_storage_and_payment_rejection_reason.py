import rentals.storage
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0019_rename_payments_pa_method__517a4d_idx_payments_pa_method_a19b8b_idx"),
    ]

    operations = [
        migrations.AddField(
            model_name="manualpayment",
            name="rejection_reason",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AlterField(
            model_name="paymentaccount",
            name="qr_code",
            field=models.ImageField(
                blank=True,
                null=True,
                storage=rentals.storage.SupabaseStorage(bucket="payment-qr-codes"),
                upload_to="payment_accounts/",
            ),
        ),
    ]
