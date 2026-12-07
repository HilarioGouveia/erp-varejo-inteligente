from decimal import Decimal
from datetime import datetime, time

from django.utils import timezone

from .models import FinancialTransaction


def record_financial_transaction(*, store_id, direction, category, amount, source_type,
                                 source_id, payment_method="", reference="", description="",
                                 cash_session_id=None, actor_id=None, occurred_at=None,
                                 account_id=None, cost_center_id=None, competence_date=None):
    amount = Decimal(str(amount))
    if amount <= 0 or not store_id:
        return None
    transaction, _created = FinancialTransaction.objects.get_or_create(
        source_type=source_type,
        source_id=str(source_id),
        defaults={
            "store_id": store_id,
            "cash_session_id": cash_session_id,
            "account_id": account_id,
            "cost_center_id": cost_center_id,
            "direction": direction,
            "category": category,
            "amount": amount,
            "payment_method": payment_method or "",
            "reference": reference or "",
            "description": description or "",
            "created_by_id": actor_id,
            "occurred_at": occurred_at or timezone.now(),
            "competence_date": competence_date,
        },
    )
    return transaction


def record_sale_payment(payment_id, actor_id=None):
    from erp_varejo.modules.sales.models import SalePayment

    payment = SalePayment.objects.select_related("sale", "sale__cash_session").get(pk=payment_id)
    if payment.status != SalePayment.Status.RECEIVED or payment.method == SalePayment.Method.ON_ACCOUNT:
        return None
    return record_financial_transaction(
        store_id=payment.sale.store_id,
        cash_session_id=payment.sale.cash_session_id,
        direction=FinancialTransaction.Direction.INCOME,
        category="SALE",
        amount=payment.amount,
        payment_method=payment.method,
        reference=payment.sale.reference,
        description=f"Recebimento da venda {payment.sale.reference}",
        source_type="SALE_PAYMENT",
        source_id=payment.pk,
        actor_id=actor_id or payment.sale.created_by_id,
        occurred_at=payment.created_at,
    )


def record_receivable_settlement(receivable, actor_id=None):
    occurred_at = timezone.make_aware(datetime.combine(receivable.payment_date, time(12))) if receivable.payment_date else receivable.paid_at
    return record_financial_transaction(
        store_id=receivable.store_id,
        direction=FinancialTransaction.Direction.INCOME,
        category="RECEIVABLE_SETTLEMENT",
        amount=receivable.settled_amount or receivable.balance,
        payment_method=receivable.settlement_method,
        reference=receivable.settlement_reference or receivable.reference,
        description=f"Liquidação do recebível {receivable.reference}",
        source_type="RECEIVABLE_SETTLEMENT",
        source_id=receivable.pk,
        actor_id=actor_id or receivable.paid_by_id,
        occurred_at=occurred_at,
        account_id=receivable.account_id,
        cost_center_id=receivable.cost_center_id,
    )


def record_payable_settlement(payable, actor_id=None):
    occurred_at = timezone.make_aware(datetime.combine(payable.payment_date, time(12))) if payable.payment_date else payable.paid_at
    return record_financial_transaction(
        store_id=payable.store_id,
        direction=FinancialTransaction.Direction.EXPENSE,
        category="PAYABLE_SETTLEMENT",
        amount=payable.settled_amount or payable.amount,
        payment_method=payable.settlement_method,
        reference=payable.settlement_reference or payable.reference,
        description=f"Liquidação da conta a pagar {payable.reference}",
        source_type="PAYABLE_SETTLEMENT",
        source_id=payable.pk,
        actor_id=actor_id or payable.paid_by_id,
        occurred_at=occurred_at,
        account_id=payable.account_id,
        cost_center_id=payable.cost_center_id,
    )


def record_sale_refund(refund, actor_id=None):
    payment = refund.payment
    sale = payment.sale
    return record_financial_transaction(
        store_id=sale.store_id,
        cash_session_id=refund.cash_session_id or sale.cash_session_id,
        direction=FinancialTransaction.Direction.EXPENSE,
        category="SALE_REFUND",
        amount=refund.amount,
        payment_method=payment.method,
        reference=refund.gateway_refund_id or refund.gateway_payment_id or sale.reference,
        description=f"Reembolso da venda {sale.reference}",
        source_type="SALE_REFUND",
        source_id=refund.pk,
        actor_id=actor_id or refund.processed_by_id,
        occurred_at=refund.processed_at,
    )
