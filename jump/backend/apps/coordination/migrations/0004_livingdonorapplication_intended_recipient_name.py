from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("coordination", "0003_livingdonorprofile"),
    ]

    operations = [
        migrations.AddField(
            model_name="livingdonorapplication",
            name="intended_recipient_name",
            field=models.CharField(blank=True, default="", max_length=200),
        ),
    ]
