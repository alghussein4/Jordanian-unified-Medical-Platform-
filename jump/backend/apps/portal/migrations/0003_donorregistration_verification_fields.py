import apps.portal.models
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0002_donorregistration_national_id_unique"),
        ("coordination", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="donorregistration",
            name="is_verified",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="donorregistration",
            name="verification_token",
            field=models.CharField(
                default=apps.portal.models._gen_verification_token,
                max_length=64,
                unique=True,
            ),
        ),
        migrations.AddField(
            model_name="donorregistration",
            name="coordination_donor",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="portal_registration",
                to="coordination.donor",
            ),
        ),
    ]
