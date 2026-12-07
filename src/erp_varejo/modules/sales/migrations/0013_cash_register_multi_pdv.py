import django.db.models.deletion
from django.db import migrations, models


def assign_registers_and_legacy_sales(apps, schema_editor):
    CashRegister = apps.get_model("sales", "CashRegister")
    CashSession = apps.get_model("sales", "CashSession")
    Sale = apps.get_model("sales", "Sale")
    database = schema_editor.connection.alias
    store_ids = set(CashSession.objects.using(database).values_list("store_id", flat=True))
    for store_id in store_ids:
        register, _ = CashRegister.objects.using(database).get_or_create(
            store_id=store_id, code="PDV-01", defaults={"name": "PDV 01", "active": True},
        )
        sessions = CashSession.objects.using(database).filter(store_id=store_id).order_by("opened_at", "pk")
        for session in sessions:
            CashSession.objects.using(database).filter(pk=session.pk).update(cash_register_id=register.pk)
            sales = Sale.objects.using(database).filter(
                store_id=store_id, channel="POS", cash_session__isnull=True,
                created_at__gte=session.opened_at,
            )
            if session.closed_at:
                sales = sales.filter(created_at__lte=session.closed_at)
            sales.update(cash_session_id=session.pk)


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0008_alter_stocktransfer_options"),
        ("sales", "0012_cashsession"),
    ]

    operations = [
        migrations.CreateModel(
            name="CashRegister",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=24)),
                ("name", models.CharField(max_length=80)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("store", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                            related_name="cash_registers", to="inventory.store")),
            ],
            options={
                "ordering": ("store_id", "code"),
                "permissions": [("manage_cashregister", "Can manage store cash registers")],
            },
        ),
        migrations.AddConstraint(
            model_name="cashregister",
            constraint=models.UniqueConstraint(fields=("store", "code"), name="uniq_cash_register_code_per_store"),
        ),
        migrations.RemoveConstraint(
            model_name="cashsession",
            name="uniq_open_cash_session_per_store",
        ),
        migrations.AddField(
            model_name="cashsession",
            name="cash_register",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="sessions", to="sales.cashregister"),
        ),
        migrations.AddField(
            model_name="sale",
            name="cash_session",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="sales", to="sales.cashsession"),
        ),
        migrations.AddField(
            model_name="salerefund",
            name="cash_session",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="refunds", to="sales.cashsession"),
        ),
        migrations.RunPython(assign_registers_and_legacy_sales, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="cashsession",
            name="cash_register",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                    related_name="sessions", to="sales.cashregister"),
        ),
        migrations.AddConstraint(
            model_name="cashsession",
            constraint=models.UniqueConstraint(condition=models.Q(("status", "OPEN")),
                                               fields=("cash_register",), name="uniq_open_session_per_register"),
        ),
    ]
