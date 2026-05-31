from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0003_donorregistration_verification_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="donorregistration",
            name="email_confirmed",
            field=models.BooleanField(default=False),
        ),
    ]
