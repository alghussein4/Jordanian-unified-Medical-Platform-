from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('patients', '0005_patient_user_relative'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='relative',
            constraint=models.UniqueConstraint(
                fields=['patient', 'national_id'],
                condition=~models.Q(national_id=''),
                name='uniq_relative_patient_nid_when_present',
            ),
        ),
    ]
