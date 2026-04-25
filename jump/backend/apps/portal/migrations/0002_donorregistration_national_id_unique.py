from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("portal", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="donorregistration",
            name="national_id",
            field=models.CharField(max_length=20, unique=True),
        ),
    ]
