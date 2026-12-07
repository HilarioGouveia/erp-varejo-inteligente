from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0013_cash_register_multi_pdv"),
    ]

    operations = [
        migrations.AddField(
            model_name="saleitem",
            name="unit_cost_snapshot",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
    ]
