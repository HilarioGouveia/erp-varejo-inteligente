import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q
from django.utils import timezone


def backfill_financial_transactions(apps, schema_editor):
    FinancialTransaction = apps.get_model("finance", "FinancialTransaction")
    SalePayment = apps.get_model("sales", "SalePayment")
    Sale = apps.get_model("sales", "Sale")
    Receivable = apps.get_model("finance", "Receivable")
    Payable = apps.get_model("finance", "Payable")
    SaleRefund = apps.get_model("sales", "SaleRefund")
    CashSession = apps.get_model("sales", "CashSession")
    database = schema_editor.connection.alias

    def create(source_type, source_id, store_id, direction, category, amount, payment_method,
               reference, description, occurred_at, actor_id=None, cash_session_id=None):
        if not store_id or amount is None or amount <= 0:
            return
        FinancialTransaction.objects.using(database).get_or_create(
            source_type=source_type, source_id=str(source_id),
            defaults={"store_id": store_id, "direction": direction, "category": category,
                      "amount": amount, "payment_method": payment_method or "", "reference": reference or "",
                      "description": description or "", "occurred_at": occurred_at or timezone.now(),
                      "created_by_id": actor_id, "cash_session_id": cash_session_id},
        )

    for payment in SalePayment.objects.using(database).filter(status="RECEIVED").exclude(method="ON_ACCOUNT"):
        sale = Sale.objects.using(database).filter(pk=payment.sale_id).first()
        if sale:
            create("SALE_PAYMENT", payment.pk, sale.store_id, "INCOME", "SALE", payment.amount,
                   payment.method, sale.reference, f"Recebimento da venda {sale.reference}",
                   payment.created_at, sale.created_by_id, sale.cash_session_id)

    for entry in Receivable.objects.using(database).filter(status="PAID"):
        amount = entry.settled_amount or (entry.amount - entry.credited_amount)
        create("RECEIVABLE_SETTLEMENT", entry.pk, entry.store_id, "INCOME", "RECEIVABLE_SETTLEMENT",
               amount, entry.settlement_method, entry.settlement_reference or entry.reference,
               f"Liquidação do recebível {entry.reference}", entry.paid_at, entry.paid_by_id)

    for entry in Payable.objects.using(database).filter(status="PAID"):
        create("PAYABLE_SETTLEMENT", entry.pk, entry.store_id, "EXPENSE", "PAYABLE_SETTLEMENT",
               entry.settled_amount or entry.amount, entry.settlement_method,
               entry.settlement_reference or entry.reference,
               f"Liquidação da conta a pagar {entry.reference}", entry.paid_at, entry.paid_by_id)

    refunds = SaleRefund.objects.using(database).filter(status="REFUNDED").select_related("payment")
    for refund in refunds:
        sale = Sale.objects.using(database).filter(pk=refund.payment.sale_id).first()
        if sale:
            create("SALE_REFUND", refund.pk, sale.store_id, "EXPENSE", "SALE_REFUND", refund.amount,
                   refund.payment.method, refund.gateway_refund_id or refund.gateway_payment_id or sale.reference,
                   f"Reembolso da venda {sale.reference}", refund.processed_at or refund.created_at,
                   refund.processed_by_id, refund.cash_session_id or sale.cash_session_id)

    for session in CashSession.objects.using(database).select_related("cash_register"):
        register_code = session.cash_register.code
        create("CASH_SESSION_OPENING", session.pk, session.store_id, "INCOME", "CASH_OPENING",
               session.opening_amount, "CASH", register_code,
               f"Fundo inicial do {session.cash_register.name}", session.opened_at,
               session.opened_by_id, session.pk)
        if session.variance:
            create("CASH_SESSION_VARIANCE", session.pk, session.store_id,
                   "INCOME" if session.variance > 0 else "EXPENSE", "CASH_VARIANCE",
                   abs(session.variance), "CASH", register_code,
                   f"Diferença de fechamento do {session.cash_register.name}", session.closed_at,
                   session.closed_by_id, session.pk)


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0009_settlement_metadata"),
        ("sales", "0013_cash_register_multi_pdv"),
        ("inventory", "0008_alter_stocktransfer_options"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="FinancialTransaction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("direction", models.CharField(choices=[("INCOME", "Entrada"), ("EXPENSE", "Saída")], max_length=8)),
                ("category", models.CharField(max_length=40)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("payment_method", models.CharField(blank=True, max_length=20)),
                ("reference", models.CharField(blank=True, max_length=120)),
                ("description", models.CharField(blank=True, max_length=240)),
                ("source_type", models.CharField(max_length=32)),
                ("source_id", models.CharField(max_length=80)),
                ("occurred_at", models.DateTimeField(default=timezone.now)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("cash_session", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                                    related_name="financial_transactions", to="sales.cashsession")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name="financial_transactions", to=settings.AUTH_USER_MODEL)),
                ("store", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                             related_name="financial_transactions", to="inventory.store")),
            ],
            options={
                "ordering": ("-occurred_at", "-pk"),
                "permissions": [("create_financialtransaction", "Can record a financial expense")],
            },
        ),
        migrations.AddConstraint(
            model_name="financialtransaction",
            constraint=models.CheckConstraint(condition=Q(amount__gt=0), name="financial_transaction_amount_positive"),
        ),
        migrations.AddConstraint(
            model_name="financialtransaction",
            constraint=models.UniqueConstraint(fields=("source_type", "source_id"), name="uniq_financial_source_event"),
        ),
        migrations.RunPython(backfill_financial_transactions, migrations.RunPython.noop),
    ]
