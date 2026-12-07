from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0008_alter_mercadopagoattempt_status"),
    ]

    operations = [
        migrations.AddField(
            model_name="receivable",
            name="settled_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="receivable",
            name="settlement_method",
            field=models.CharField(blank=True, choices=[("MANUAL", "Manual"), ("CASH", "Dinheiro"),
                ("PIX", "PIX"), ("CARD", "Cartão"), ("BANK_TRANSFER", "Transferência bancária"),
                ("MERCADO_PAGO", "Mercado Pago"), ("OTHER", "Outro")], max_length=20),
        ),
        migrations.AddField(
            model_name="receivable",
            name="settlement_reference",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AddField(
            model_name="payable",
            name="settled_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="payable",
            name="settlement_method",
            field=models.CharField(blank=True, choices=[("MANUAL", "Manual"), ("CASH", "Dinheiro"),
                ("PIX", "PIX"), ("CARD", "Cartão"), ("BANK_TRANSFER", "Transferência bancária"),
                ("OTHER", "Outro")], max_length=20),
        ),
        migrations.AddField(
            model_name="payable",
            name="settlement_reference",
            field=models.CharField(blank=True, max_length=120),
        ),
    ]
