from decimal import Decimal, InvalidOperation
import logging

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from erp_varejo.config.observability import current_request_id
from erp_varejo.modules.sales.models import SalePayment, SaleRefund

from .models import MercadoPagoAttempt, Receivable
from .providers.mercadopago import MercadoPagoAdapter


logger = logging.getLogger("erp_varejo.integrations.mercadopago")


class GatewayReconciliationError(Exception):
    pass


def _provider_snapshot(order):
    payments = order.get("transactions", {}).get("payments", []) or []
    refunds = order.get("transactions", {}).get("refunds", []) or []
    return {
        "id": str(order.get("id", "")),
        "external_reference": str(order.get("external_reference", "")),
        "status": str(order.get("status", "")),
        "status_detail": str(order.get("status_detail", "")),
        "currency": str(order.get("currency") or order.get("currency_id") or ""),
        "total_amount": str(order.get("total_amount", "")),
        "total_paid_amount": str(order.get("total_paid_amount", "")),
        "payments": [{"id": str(p.get("id", "")), "status": str(p.get("status", "")),
                       "amount": str(p.get("amount", ""))} for p in payments],
        "refunds": [{"id": str(p.get("id", "")), "transaction_id": str(p.get("transaction_id", "")),
                      "status": str(p.get("status", "")), "amount": str(p.get("amount", ""))}
                     for p in refunds],
    }


@transaction.atomic
def reconcile_mercado_pago_attempt(attempt_id, order):
    attempt = MercadoPagoAttempt.objects.select_for_update().select_related(
        "receivable", "receivable__store",
    ).get(pk=attempt_id)
    if attempt.receivable.store_id and attempt.receivable.store.is_demo:
        raise GatewayReconciliationError("Conciliação real do Mercado Pago está bloqueada no workspace de demonstração.")
    order_id = str(order.get("id", ""))
    if order_id and attempt.order_id not in (None, order_id):
        raise GatewayReconciliationError("A order consultada não corresponde à tentativa local.")
    if order.get("external_reference") != attempt.external_reference:
        raise GatewayReconciliationError("A referência externa da order não corresponde à cobrança local.")

    provider_status = str(order.get("status", ""))
    attempt.order_id = order_id or attempt.order_id
    attempt.provider_status = provider_status[:40]
    attempt.provider_snapshot = _provider_snapshot(order)
    attempt.last_reconciled_at = timezone.now()
    attempt.reconcile_attempt_count += 1
    attempt.reconciliation_issue = ""

    if provider_status == "processed":
        if not order_id:
            raise GatewayReconciliationError("A order consultada não retornou identificador.")
        try:
            total = Decimal(str(order["total_amount"]))
            paid = Decimal(str(order["total_paid_amount"]))
        except (KeyError, InvalidOperation, TypeError):
            raise GatewayReconciliationError("A order não retornou valores válidos para conciliação.")
        if total != attempt.amount or paid != attempt.amount:
            raise GatewayReconciliationError("O valor aprovado não corresponde ao valor integral da cobrança.")
        currency = order.get("currency") or order.get("currency_id")
        if currency != "BRL":
            raise GatewayReconciliationError("A order aprovada não está em BRL.")

        payment_rows = order.get("transactions", {}).get("payments", []) or []
        processed_payments = [p for p in payment_rows if p.get("status") == "processed" and p.get("id")]
        transaction_id = str(processed_payments[0]["id"]) if len(processed_payments) == 1 else ""
        if transaction_id:
            try:
                transaction_amount = Decimal(str(processed_payments[0]["amount"]))
            except (KeyError, InvalidOperation, TypeError):
                raise GatewayReconciliationError("A transação aprovada não retornou um valor válido.")
            if transaction_amount != attempt.amount:
                raise GatewayReconciliationError("O valor da transação não corresponde à cobrança.")
        attempt.payment_transaction_id = transaction_id
        receivable = Receivable.objects.select_for_update().get(pk=attempt.receivable_id)
        issue = ""
        link_issue = ""
        overpayment = Decimal("0.00")
        if not transaction_id:
            issue = "A order não contém exatamente uma transação aprovada; exige conciliação manual."

        sale_payment = SalePayment.objects.select_for_update().filter(receivable=receivable).first()
        if sale_payment:
            if sale_payment.gateway_order_id and sale_payment.gateway_order_id != order_id:
                link_issue = "O pagamento da venda já está vinculado a outra order Mercado Pago."
            elif sale_payment.gateway_payment_id and transaction_id and sale_payment.gateway_payment_id != transaction_id:
                link_issue = "O pagamento da venda já está vinculado a outra transação do gateway."
        if not issue and link_issue:
            issue = link_issue
            overpayment = attempt.amount
        elif not issue and receivable.status == Receivable.Status.OPEN:
            balance = receivable.balance
            if balance == attempt.amount:
                receivable.status = Receivable.Status.PAID
                receivable.paid_at = timezone.now()
                receivable.payment_date = timezone.localdate()
                receivable.paid_by = None
                receivable.settled_amount = balance
                receivable.settlement_method = Receivable.SettlementMethod.MERCADO_PAGO
                receivable.settlement_reference = transaction_id or order_id
                receivable.save(update_fields=("status", "paid_at", "payment_date", "paid_by", "settled_amount",
                                               "settlement_method", "settlement_reference"))
                from .ledger import record_receivable_settlement
                record_receivable_settlement(receivable, attempt.created_by_id)
            elif Decimal("0.00") < balance < attempt.amount:
                # The receivable may have been reduced after the checkout was
                # issued. Settle the remaining balance and queue the excess as
                # a refund; never silently retain the extra charge.
                receivable.status = Receivable.Status.PAID
                receivable.paid_at = timezone.now()
                receivable.payment_date = timezone.localdate()
                receivable.paid_by = None
                receivable.settled_amount = balance
                receivable.settlement_method = Receivable.SettlementMethod.MERCADO_PAGO
                receivable.settlement_reference = transaction_id or order_id
                receivable.save(update_fields=("status", "paid_at", "payment_date", "paid_by", "settled_amount",
                                               "settlement_method", "settlement_reference"))
                from .ledger import record_receivable_settlement
                record_receivable_settlement(receivable, attempt.created_by_id)
                overpayment = attempt.amount - balance
                issue = "O recebível foi reduzido após a criação do checkout; o excedente foi para reembolso pendente."
            elif balance == 0:
                overpayment = attempt.amount
                issue = "O recebível foi totalmente compensado após a criação do checkout; cobrança pendente de estorno."
            else:
                issue = "Pagamento aprovado, mas o saldo em aberto excede o valor pago."
        elif not issue and receivable.status == Receivable.Status.CANCELLED:
            overpayment = attempt.amount
            issue = "A cobrança foi aprovada após o cancelamento do recebível; estorno pendente."
        elif not issue and receivable.status == Receivable.Status.CREDITED:
            overpayment = attempt.amount
            issue = "A cobrança foi aprovada após a compensação do recebível; estorno pendente."
        elif not issue and receivable.status == Receivable.Status.PAID:
            auto_refund = SaleRefund.objects.filter(
                gateway_attempt=attempt, gateway_overpayment=True,
            ).first()
            if auto_refund and receivable.paid_by_id is None:
                overpayment = auto_refund.amount
                issue = "Há excedente recebido aguardando estorno no gateway."
            elif attempt.status == MercadoPagoAttempt.Status.PAID and receivable.paid_by_id is None:
                pass
            else:
                overpayment = attempt.amount
                issue = "O recebível já havia sido pago por outra liquidação; estorno pendente."
        if sale_payment and transaction_id and not (
            sale_payment.gateway_order_id and sale_payment.gateway_order_id != order_id
        ) and not (
            sale_payment.gateway_payment_id and sale_payment.gateway_payment_id != transaction_id
        ):
            sale_payment.gateway_provider = SalePayment.Gateway.MERCADO_PAGO
            sale_payment.gateway_order_id = order_id
            sale_payment.gateway_payment_id = transaction_id
            sale_payment.save(update_fields=("gateway_provider", "gateway_order_id", "gateway_payment_id"))
        if not issue and receivable.status == Receivable.Status.PAID and sale_payment:
            from erp_varejo.modules.sales.adapters import DjangoSalesAdapter
            DjangoSalesAdapter().award_loyalty_points(sale_payment.sale_id, attempt.created_by_id)
        if overpayment > 0 and sale_payment and attempt.created_by_id:
            SaleRefund.objects.get_or_create(
                gateway_attempt=attempt,
                gateway_overpayment=True,
                defaults={
                    "payment": sale_payment,
                    "amount": overpayment,
                    "reason": "Estorno automático de valor recebido além do saldo do recebível.",
                    "requested_by_id": attempt.created_by_id,
                    "gateway_order_id": order_id,
                    "gateway_payment_id": transaction_id,
                },
            )
        elif overpayment > 0:
            issue += " Não foi possível criar a solicitação automática de estorno; requer ajuste manual."
        attempt.status = MercadoPagoAttempt.Status.REVIEW if issue else MercadoPagoAttempt.Status.PAID
        attempt.reconciliation_issue = issue
        attempt.failure_message = ""
    elif provider_status in ("failed",):
        attempt.status = MercadoPagoAttempt.Status.FAILED
        attempt.failure_message = "O Mercado Pago recusou ou falhou ao processar a cobrança."
    elif provider_status in ("cancelled", "canceled"):
        attempt.status = MercadoPagoAttempt.Status.CANCELLED
        attempt.failure_message = "A order foi cancelada no Mercado Pago."
    elif attempt.status not in (MercadoPagoAttempt.Status.PAID, MercadoPagoAttempt.Status.REVIEW):
        attempt.status = MercadoPagoAttempt.Status.PENDING
        attempt.failure_message = ""

    attempt.save(update_fields=(
        "order_id", "provider_status", "provider_snapshot", "last_reconciled_at", "reconcile_attempt_count",
        "reconciliation_issue", "payment_transaction_id", "status", "failure_message", "updated_at",
    ))
    logger.info(
        "payment_reconciliation request_id=%s attempt_id=%s receivable_id=%s provider_status=%s local_status=%s issue=%s",
        current_request_id(), attempt.pk, attempt.receivable_id, attempt.provider_status,
        attempt.status, bool(attempt.reconciliation_issue),
    )
    return attempt


def process_mercado_pago_refund(refund_id, actor_id):
    with transaction.atomic():
        refund = SaleRefund.objects.select_for_update().select_related("payment", "payment__sale__store").get(pk=refund_id)
        payment = refund.payment
        if payment.sale.store.is_demo:
            raise ValidationError("Reembolsos reais do Mercado Pago estão bloqueados no workspace de demonstração.")
        if refund.status == SaleRefund.Status.REFUNDED:
            return refund
        if refund.status == SaleRefund.Status.PROCESSING and refund.gateway_refund_id:
            raise ValidationError("Este reembolso já está sendo processado.")
        attempt = refund.gateway_attempt
        if payment.gateway_provider != SalePayment.Gateway.MERCADO_PAGO and not attempt:
            raise ValidationError("O pagamento não está vinculado ao Mercado Pago.")
        order_id = refund.gateway_order_id or (attempt.order_id if attempt else payment.gateway_order_id)
        payment_id = (refund.gateway_payment_id or
                      (attempt.payment_transaction_id if attempt else payment.gateway_payment_id))
        if not (order_id and payment_id):
            raise ValidationError("A order e a transação Mercado Pago precisam estar conciliadas antes do reembolso.")
        refunds_for_order = SaleRefund.objects.filter(payment=payment)
        provider_amount = payment.amount
        if attempt:
            refunds_for_order = refunds_for_order.filter(gateway_attempt=attempt)
            provider_amount = attempt.amount
        allocated = sum(
            refunds_for_order.exclude(pk=refund.pk).values_list("amount", flat=True),
            start=Decimal("0.00"),
        )
        if allocated + refund.amount > provider_amount:
            raise ValidationError("O total de reembolsos excede o valor pago.")

        refund.status = SaleRefund.Status.PROCESSING
        refund.gateway_order_id = order_id
        refund.gateway_payment_id = payment_id
        refund.gateway_attempt_count += 1
        refund.gateway_last_attempt_at = timezone.now()
        refund.gateway_error = ""
        # A bodyless request is the provider's full-order refund form. Any
        # previous local refund makes this request a partial transaction refund.
        amount = None if refund.amount == provider_amount and allocated == 0 else refund.amount
        refund.save(update_fields=(
            "status", "gateway_order_id", "gateway_payment_id", "gateway_attempt_count",
            "gateway_last_attempt_at", "gateway_error",
        ))

    adapter = MercadoPagoAdapter()
    try:
        result = adapter.refund_order(
            refund.gateway_order_id, refund.gateway_payment_id, amount, refund.gateway_idempotency_key,
        )
    except APIException as exc:
        with transaction.atomic():
            refund = SaleRefund.objects.select_for_update().get(pk=refund_id)
            refund.status = SaleRefund.Status.FAILED
            refund.gateway_error = str(exc.detail)[:240]
            refund.gateway_status = getattr(exc, "provider_status", "ERROR") or "ERROR"
            refund.save(update_fields=("status", "gateway_error", "gateway_status"))
        logger.warning(
            "refund_processing_failed request_id=%s refund_id=%s status=%s exception_type=%s",
            current_request_id(), refund_id, getattr(exc, "provider_status", "ERROR"), type(exc).__name__,
        )
        raise

    refund_rows = result.get("transactions", {}).get("refunds", []) or []
    matching = []
    for row in refund_rows:
        try:
            amount_matches = Decimal(str(row.get("amount", "0"))) == refund.amount
        except (InvalidOperation, TypeError):
            amount_matches = False
        if row.get("transaction_id") == refund.gateway_payment_id and amount_matches:
            matching.append(row)
    with transaction.atomic():
        refund = SaleRefund.objects.select_for_update().get(pk=refund_id)
        gateway_refund = matching[-1] if matching else None
        refund.gateway_status = str((gateway_refund or {}).get("status") or result.get("status", ""))[:40]
        if gateway_refund and gateway_refund.get("id"):
            refund.gateway_refund_id = str(gateway_refund["id"])
        refund_confirmed = bool(gateway_refund and gateway_refund.get("status") == "processed")
        refund_confirmed = refund_confirmed or (result.get("status") == "refunded" and amount is None)
        if refund_confirmed:
            refund.status = SaleRefund.Status.REFUNDED
            refund.processed_by_id = actor_id
            refund.processed_at = timezone.now()
            refund.gateway_error = ""
        else:
            refund.status = SaleRefund.Status.PROCESSING
        refund.save(update_fields=(
            "status", "gateway_status", "gateway_refund_id", "processed_by", "processed_at",
            "gateway_error",
        ))
        if refund_confirmed:
            from .ledger import record_sale_refund
            record_sale_refund(refund, actor_id)
    logger.info(
        "refund_processing request_id=%s refund_id=%s local_status=%s provider_status=%s",
        current_request_id(), refund.pk, refund.status, refund.gateway_status or "unknown",
    )
    return refund


def reconcile_mercado_pago_refund(refund_id, actor_id):
    refund = SaleRefund.objects.select_related("payment", "payment__sale__store").get(pk=refund_id)
    if refund.payment.sale.store.is_demo:
        raise ValidationError("Consultas reais do Mercado Pago estão bloqueadas no workspace de demonstração.")
    if not refund.gateway_order_id or not refund.gateway_refund_id:
        raise ValidationError("Não há ID de reembolso do gateway para consultar. Tente novamente o envio idempotente.")
    order = MercadoPagoAdapter().get_order(refund.gateway_order_id)
    refunds = order.get("transactions", {}).get("refunds", []) or []
    provider_refund = next((row for row in refunds if str(row.get("id")) == refund.gateway_refund_id), None)
    if not provider_refund:
        raise GatewayReconciliationError("O Mercado Pago não retornou o reembolso registrado localmente.")
    with transaction.atomic():
        refund = SaleRefund.objects.select_for_update().get(pk=refund_id)
        refund.gateway_status = str(provider_refund.get("status", ""))[:40]
        if refund.gateway_status == "processed":
            refund.status = SaleRefund.Status.REFUNDED
            refund.processed_by_id = actor_id
            refund.processed_at = timezone.now()
            refund.gateway_error = ""
        else:
            refund.status = SaleRefund.Status.PROCESSING
        refund.save(update_fields=("status", "gateway_status", "processed_by", "processed_at", "gateway_error"))
        if refund.status == SaleRefund.Status.REFUNDED:
            from .ledger import record_sale_refund
            record_sale_refund(refund, actor_id)
    logger.info(
        "refund_reconciliation request_id=%s refund_id=%s local_status=%s provider_status=%s",
        current_request_id(), refund.pk, refund.status, refund.gateway_status or "unknown",
    )
    return refund
