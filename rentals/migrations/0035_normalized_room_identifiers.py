from django.db import migrations, models
from django.db.models.functions import Lower, Trim


class Migration(migrations.Migration):

    dependencies = [
        ('rentals', '0034_leaseextensionrequest'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='unit',
            constraint=models.UniqueConstraint(
                Lower(Trim('number')),
                name='unique_normalized_unit_number',
            ),
        ),
        migrations.AddConstraint(
            model_name='room',
            constraint=models.UniqueConstraint(
                Lower(Trim('name')),
                name='unique_normalized_room_name',
            ),
        ),
    ]
