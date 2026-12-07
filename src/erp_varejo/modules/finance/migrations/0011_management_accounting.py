import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0010_financial_transaction"),
        ("inventory", "0008_alter_stocktransfer_options"),
        ("workspaces", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="ChartOfAccount",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=32)),
                ("name", models.CharField(max_length=120)),
                ("group", models.CharField(choices=[("REVENUE", "Receitas"), ("SALES_DEDUCTION", "Deduções de vendas"), ("COST_OF_GOODS_SOLD", "Custo das mercadorias vendidas"), ("OPERATING_EXPENSE", "Despesas operacionais"), ("FINANCIAL_EXPENSE", "Despesas financeiras"), ("OTHER_EXPENSE", "Outras despesas"), ("FINANCIAL_INCOME", "Receitas financeiras"), ("OTHER_INCOME", "Outras receitas")], max_length=24)),
                ("system_key", models.CharField(blank=True, choices=[("SALES", "Vendas"), ("RETURNS", "Devoluções de vendas"), ("COGS", "CMV")], max_length=12)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="children", to="finance.chartofaccount")),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="chart_of_accounts", to="workspaces.workspace")),
            ],
            options={"ordering": ("code", "name"), "permissions": [("manage_chartofaccount", "Can manage the management chart of accounts")]},
        ),
        migrations.CreateModel(
            name="CostCenter",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=32)),
                ("name", models.CharField(max_length=120)),
                ("active", models.BooleanField(default=True)),
                ("is_default", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="children", to="finance.costcenter")),
                ("store", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cost_centers", to="inventory.store")),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="cost_centers", to="workspaces.workspace")),
            ],
            options={"ordering": ("code", "name"), "permissions": [("manage_costcenter", "Can manage cost centers")]},
        ),
        migrations.AddConstraint(model_name="chartofaccount", constraint=models.UniqueConstraint(fields=("workspace", "code"), name="uniq_account_code_workspace")),
        migrations.AddConstraint(model_name="chartofaccount", constraint=models.UniqueConstraint(condition=~Q(("system_key", "")), fields=("workspace", "system_key"), name="uniq_system_account_workspace")),
        migrations.AddConstraint(model_name="costcenter", constraint=models.UniqueConstraint(fields=("workspace", "code"), name="uniq_cost_center_code_workspace")),
        migrations.AddConstraint(model_name="costcenter", constraint=models.UniqueConstraint(condition=Q(("is_default", True), ("store__isnull", False)), fields=("store",), name="uniq_default_cost_center_store")),
        migrations.AddField(model_name="financialtransaction", name="account", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="financial_transactions", to="finance.chartofaccount")),
        migrations.AddField(model_name="financialtransaction", name="cost_center", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="financial_transactions", to="finance.costcenter")),
        migrations.AddField(model_name="financialtransaction", name="competence_date", field=models.DateField(blank=True, null=True)),
        migrations.AddField(model_name="receivable", name="payment_date", field=models.DateField(blank=True, null=True)),
        migrations.AddField(model_name="payable", name="payment_date", field=models.DateField(blank=True, null=True)),
    ]
