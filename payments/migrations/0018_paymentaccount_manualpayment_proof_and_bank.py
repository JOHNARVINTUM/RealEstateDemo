import django.db.models.deletion
import payments.models
import rentals.storage
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0017_manualpayment_lease_approved_at'),
    ]

    operations = [
        migrations.CreateModel(
            name='PaymentAccount',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('method', models.CharField(choices=[('GCASH', 'GCash'), ('BANK', 'Bank Transfer')], max_length=10)),
                ('label', models.CharField(max_length=100)),
                ('account_name', models.CharField(max_length=150)),
                ('account_number', models.CharField(max_length=100)),
                ('bank_name', models.CharField(blank=True, default='', max_length=150)),
                ('qr_code', models.ImageField(blank=True, null=True, upload_to='payment_accounts/')),
                ('instructions', models.TextField(blank=True, default='')),
                ('is_enabled', models.BooleanField(default=True)),
                ('display_order', models.PositiveSmallIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'ordering': ['display_order', 'id']},
        ),
        migrations.AddIndex(
            model_name='paymentaccount',
            index=models.Index(fields=['method', 'is_enabled', 'display_order'], name='payments_pa_method__517a4d_idx'),
        ),
        migrations.AddField(
            model_name='manualpayment',
            name='payment_proof',
            field=models.FileField(blank=True, default='', help_text='Tenant-uploaded payment receipt or screenshot.', storage=rentals.storage.SupabaseStorage(bucket='user-files'), upload_to='payment_proofs/', validators=[payments.models.validate_payment_proof_upload]),
        ),
        migrations.AlterField(
            model_name='manualpayment',
            name='payment_method',
            field=models.CharField(choices=[('GCASH', 'GCash QR'), ('BANK', 'Bank Transfer'), ('CASH', 'Face-to-Face Cash'), ('PAYMONGO', 'PayMongo Checkout')], default='GCASH', max_length=10),
        ),
    ]
