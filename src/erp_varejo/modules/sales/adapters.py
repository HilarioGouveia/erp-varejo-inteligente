from django.db import transaction
from django.utils import timezone
from django.db.models import Sum
from django.db.models import Q
from decimal import Decimal

from erp_varejo.modules.catalog.models import Product
from erp_varejo.modules.finance.models import MercadoPagoAttempt, Receivable, ReceivableCredit
from erp_varejo.modules.inventory.models import StockBalance, StockMovement, Store

from .models import (Sale, SaleItem, SalePayment, SaleRefund, SaleReturn,
                     SaleReturnItem, SalesOrder, SalesOrderEvent, SalesOrderItem,
                     StockReservation)
from .ports import (OrderSnapshot, ReturnableItem, ReturnablePayment, ReturnableReceivable,
                    SaleForCancellation, SaleForReturn, SellableProduct)


class DjangoSalesAdapter:
    def __init__(self, cash_session_id=None):
        self.cash_session_id = cash_session_id

    def transaction(self):
        return transaction.atomic()

    def get_active_product(self, product_id, store_id):
        store = Store.objects.filter(pk=store_id).only("workspace_id").first()
        product = Product.objects.filter(
            pk=product_id, active=True, workspace_id=store.workspace_id if store else None,
        ).first()
        if product is None:
            return None
        return SellableProduct(id=product.pk, sku=product.sku, unit_price=product.sale_price,
                               unit_cost=product.cost_price)

    def lock_stock_quantity(self, product_id, store_id):
        Store.objects.select_for_update().get(pk=store_id)
        balance = StockBalance.objects.select_for_update().filter(
            product_id=product_id, store_id=store_id).first()
        if balance is None:
            return None
        reserved = StockReservation.objects.filter(
            store_id=store_id, product_id=product_id,
            status=StockReservation.Status.ACTIVE,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
        return balance.quantity - reserved

    def create_sale(self, reference, store_id, customer_id, actor_id):
        return Sale.objects.create(reference=reference, store_id=store_id,
                                   customer_id=customer_id, created_by_id=actor_id,
                                   cash_session_id=self.cash_session_id, total=0).pk

    def add_sale_item(self, sale_id, product_id, quantity, unit_price, unit_cost, discount):
        SaleItem.objects.create(sale_id=sale_id, product_id=product_id, quantity=quantity,
                                unit_price=unit_price, unit_cost_snapshot=unit_cost,
                                discount=discount)

    def decrease_stock(self, product_id, store_id, quantity, reference, actor_id):
        balance = StockBalance.objects.select_for_update().get(
            product_id=product_id, store_id=store_id)
        balance.quantity -= quantity
        balance.save(update_fields=("quantity", "updated_at"))
        StockMovement.objects.create(product_id=product_id, store_id=store_id,
                                     kind=StockMovement.Kind.SALE,
                                     quantity_delta=-quantity, reference=reference,
                                     performed_by_id=actor_id)

    def set_sale_total(self, sale_id, total):
        Sale.objects.filter(pk=sale_id).update(total=total)

    def create_receivable(self, customer_id, store_id, reference, amount, due_date):
        return Receivable.objects.create(customer_id=customer_id, reference=reference,
                                         store_id=store_id, amount=amount, due_date=due_date).pk

    def add_sale_payment(self, sale_id, method, amount, due_date):
        status = (SalePayment.Status.PENDING if method == SalePayment.Method.ON_ACCOUNT
                  else SalePayment.Status.RECEIVED)
        payment = SalePayment.objects.create(sale_id=sale_id, method=method, amount=amount,
                                             due_date=due_date, status=status)
        if status == SalePayment.Status.RECEIVED:
            from erp_varejo.modules.finance.ledger import record_sale_payment
            record_sale_payment(payment.pk)
        return payment.pk

    def link_payment_receivable(self, payment_id, receivable_id):
        SalePayment.objects.filter(pk=payment_id).update(receivable_id=receivable_id)

    def award_loyalty_points(self, sale_id, actor_id):
        from erp_varejo.modules.customers.loyalty import earn_for_sale
        sale = Sale.objects.select_related("store").get(pk=sale_id)
        earn_for_sale(sale, actor_id)

    def reverse_loyalty_for_cancellation(self, sale_id, actor_id):
        from erp_varejo.modules.customers.loyalty import reverse_remaining_for_cancellation
        sale = Sale.objects.select_related("store").get(pk=sale_id)
        reverse_remaining_for_cancellation(sale, actor_id)

    def lock_sale_for_cancellation(self, sale_id):
        locked_sale = Sale.objects.select_for_update().filter(pk=sale_id).first()
        if locked_sale is None:
            return None
        list(Receivable.objects.select_for_update().filter(sale_payment__sale_id=sale_id))
        sale = Sale.objects.prefetch_related("payments__receivable", "payments__refunds").get(pk=sale_id)
        sale_items = list(SaleItem.objects.select_for_update().filter(sale_id=sale_id).order_by("pk"))
        returned = {
            row["sale_item_id"]: row["quantity__sum"]
            for row in SaleReturnItem.objects.filter(sale_item__sale_id=sale_id)
            .values("sale_item_id").annotate(Sum("quantity"))
        }
        return SaleForCancellation(
            id=sale.pk, reference=sale.reference, status=sale.status, store_id=sale.store_id,
            items=[(item.product_id, item.quantity - returned.get(item.pk, 0))
                   for item in sale_items if item.quantity > returned.get(item.pk, 0)],
            received_payments=[
                (payment.pk, payment.amount - sum(
                    (refund.amount for refund in payment.refunds.all()), start=0))
                for payment in sale.payments.all()
                if (payment.effective_status == SalePayment.Status.RECEIVED
                    and payment.amount > sum(
                        (refund.amount for refund in payment.refunds.all()), start=0))
            ],
        )

    def restore_stock(self, product_id, store_id, quantity, reference, reason, actor_id):
        Store.objects.select_for_update().get(pk=store_id)
        balance, _ = StockBalance.objects.select_for_update().get_or_create(
            product_id=product_id, store_id=store_id, defaults={"quantity": 0})
        balance.quantity += quantity
        balance.save(update_fields=("quantity", "updated_at"))
        StockMovement.objects.create(product_id=product_id, store_id=store_id,
                                     kind=StockMovement.Kind.RETURN, quantity_delta=quantity,
                                     reference=reference, reason=reason, performed_by_id=actor_id)

    def cancel_open_receivables(self, sale_id):
        Receivable.objects.select_for_update().filter(
            sale_payment__sale_id=sale_id, status=Receivable.Status.OPEN
        ).update(status=Receivable.Status.CANCELLED)

    def create_refund(self, payment_id, amount, reason, actor_id, return_id=None):
        payment = SalePayment.objects.select_related("receivable").get(pk=payment_id)
        attempt = None
        if payment.gateway_provider == SalePayment.Gateway.MERCADO_PAGO and payment.gateway_order_id:
            attempt = MercadoPagoAttempt.objects.filter(order_id=payment.gateway_order_id).first()
        SaleRefund.objects.create(
            payment=payment, amount=amount, reason=reason, requested_by_id=actor_id,
            sale_return_id=return_id, gateway_attempt=attempt, cash_session_id=self.cash_session_id,
            gateway_order_id=(payment.gateway_order_id if attempt else ""),
            gateway_payment_id=(payment.gateway_payment_id if attempt else ""),
        )

    def mark_sale_cancelled(self, sale_id, reason, actor_id):
        Sale.objects.filter(pk=sale_id).update(status=Sale.Status.CANCELLED,
                                             cancellation_reason=reason,
                                             canceled_by_id=actor_id,
                                             canceled_at=timezone.now())

    def lock_sale_for_return(self, sale_id):
        sale = Sale.objects.select_for_update().filter(pk=sale_id).first()
        if sale is None:
            return None
        receivables = list(Receivable.objects.select_for_update().filter(
            sale_payment__sale_id=sale_id).order_by("due_date", "pk"))
        payments = list(SalePayment.objects.select_for_update().filter(sale_id=sale_id)
                        .prefetch_related("receivable", "refunds").order_by("pk"))
        sale_items = list(SaleItem.objects.select_for_update().filter(sale_id=sale_id).order_by("pk"))
        item_ids = [item.pk for item in sale_items]
        returned = {
            row["sale_item_id"]: row["quantity__sum"]
            for row in SaleReturnItem.objects.filter(sale_item_id__in=item_ids)
            .values("sale_item_id").annotate(Sum("quantity"))
        }
        item_snapshots = [ReturnableItem(
            sale_item_id=item.pk, product_id=item.product_id, sold_quantity=item.quantity,
            unit_price=item.unit_price, discount=item.discount,
            already_returned=returned.get(item.pk, 0),
        ) for item in sale_items]
        payment_snapshots = [ReturnablePayment(
            payment_id=payment.pk, amount=payment.amount,
            already_refunded=sum((refund.amount for refund in payment.refunds.all()), start=0),
            status=payment.effective_status,
        ) for payment in payments]
        receivable_snapshots = [ReturnableReceivable(
            receivable_id=entry.pk, balance=entry.balance,
        ) for entry in receivables if entry.status == Receivable.Status.OPEN]
        return SaleForReturn(
            id=sale.pk, reference=sale.reference, status=sale.status,
            store_id=sale.store_id, items=item_snapshots,
            payments=payment_snapshots, receivables=receivable_snapshots,
        )

    def create_return(self, sale_id, reason, total_amount, credited_amount, refund_amount, actor_id):
        sale = Sale.objects.get(pk=sale_id)
        sequence = SaleReturn.objects.filter(sale_id=sale_id).count() + 1
        reference = f"RET-{sale.reference}-{sequence}"
        returned = SaleReturn.objects.create(
            sale_id=sale_id, reference=reference, reason=reason, total_amount=total_amount,
            credited_amount=credited_amount, refund_amount=refund_amount, created_by_id=actor_id)
        return returned.pk, reference

    def add_return_item(self, return_id, sale_item_id, quantity, amount):
        SaleReturnItem.objects.create(sale_return_id=return_id, sale_item_id=sale_item_id,
                                      quantity=quantity, amount=amount)

    def reverse_loyalty_for_return(self, return_id, actor_id):
        from erp_varejo.modules.customers.loyalty import reverse_for_return
        sale_return = SaleReturn.objects.select_related("sale", "sale__store").get(pk=return_id)
        reverse_for_return(sale_return, actor_id)

    def apply_receivable_credit(self, receivable_id, reference, amount, reason, actor_id):
        receivable = Receivable.objects.select_for_update().get(pk=receivable_id)
        if receivable.status != Receivable.Status.OPEN or amount > receivable.balance:
            raise ValueError("O saldo da conta a receber mudou durante a devolução.")
        ReceivableCredit.objects.create(
            receivable=receivable, reference=f"{reference}-AR{receivable_id}", amount=amount,
            reason=reason, created_by_id=actor_id)
        receivable.credited_amount += amount
        if receivable.balance == 0:
            receivable.status = Receivable.Status.CREDITED
        receivable.save(update_fields=("credited_amount", "status"))


class DjangoSalesOrderAdapter:
    def transaction(self):
        return transaction.atomic()

    def create_order(self, *, workspace_id, store_id, customer_id, channel,
                     external_reference, fulfillment, delivery_address, items,
                     total, actor_id):
        order = SalesOrder.objects.create(
            workspace_id=workspace_id, store_id=store_id, customer_id=customer_id,
            channel=channel, external_reference=external_reference,
            fulfillment=fulfillment, delivery_address=delivery_address,
            total=total, created_by_id=actor_id,
        )
        SalesOrderItem.objects.bulk_create([
            SalesOrderItem(order=order, product_id=item["product_id"],
                           quantity=item["quantity"], unit_price=item["unit_price"],
                           discount=item["discount"])
            for item in items
        ])
        SalesOrderEvent.objects.create(order=order, kind=SalesOrderEvent.Kind.STATUS,
                                       status=SalesOrder.Status.NEW, actor_id=actor_id,
                                       note="Pedido recebido pelo ERP.")
        return order.pk

    def lock_order(self, order_id):
        order = SalesOrder.objects.select_for_update().filter(pk=order_id).first()
        if order is None:
            return None
        return OrderSnapshot(order.pk, order.status, order.fulfillment,
                             order.payment_status, order.reservation_expires_at,
                             order.store_id)

    def reserve_order_stock(self, order_id, expires_at, actor_id):
        order = SalesOrder.objects.select_related("store").get(pk=order_id)
        if not order.store.active:
            raise ValueError("A loja está inativa.")
        Store.objects.select_for_update().get(pk=order.store_id)
        items = list(SalesOrderItem.objects.select_for_update().filter(order_id=order_id).order_by("pk"))
        for item in items:
            balance = StockBalance.objects.select_for_update().filter(
                store_id=order.store_id, product_id=item.product_id).first()
            reserved = StockReservation.objects.filter(
                store_id=order.store_id, product_id=item.product_id,
                status=StockReservation.Status.ACTIVE,
            ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
            ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
            available = (balance.quantity if balance else Decimal("0")) - reserved
            if available < item.quantity:
                raise ValueError(f"Estoque disponível insuficiente para {item.product.sku}.")
        for item in items:
            StockReservation.objects.create(
                order_item=item, store_id=order.store_id, product_id=item.product_id,
                quantity=item.quantity, expires_at=expires_at,
            )

    def update_order_status(self, order_id, status, *, actor_id=None, **fields):
        order = SalesOrder.objects.get(pk=order_id)
        order.status = status
        for field, value in fields.items():
            setattr(order, field, value)
        order.save(update_fields=("status", "updated_at", *fields.keys()))
        SalesOrderEvent.objects.create(order=order, kind=SalesOrderEvent.Kind.STATUS,
                                       status=status, actor_id=actor_id,
                                       note=fields.get("cancellation_reason", ""))

    def keep_order_reservations(self, order_id):
        order = SalesOrder.objects.only("store_id").get(pk=order_id)
        Store.objects.select_for_update().get(pk=order.store_id)
        StockReservation.objects.filter(
            order_item__order_id=order_id, status=StockReservation.Status.ACTIVE,
        ).update(expires_at=None)

    def release_order_reservations(self, order_id, *, expired=False):
        order = SalesOrder.objects.only("store_id").get(pk=order_id)
        Store.objects.select_for_update().get(pk=order.store_id)
        now = timezone.now()
        StockReservation.objects.filter(
            order_item__order_id=order_id, status=StockReservation.Status.ACTIVE,
        ).update(status=(StockReservation.Status.EXPIRED if expired else StockReservation.Status.RELEASED),
                 released_at=now)

    def finalize_order(self, order_id, actor_id):
        order = SalesOrder.objects.select_related("store").get(pk=order_id)
        Store.objects.select_for_update().get(pk=order.store_id)
        items = list(SalesOrderItem.objects.select_for_update().filter(order_id=order_id).select_related("product"))
        reservations = {r.order_item_id: r for r in StockReservation.objects.select_for_update().filter(
            order_item__order_id=order_id, status=StockReservation.Status.ACTIVE,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))}
        if len(reservations) != len(items):
            raise ValueError("A reserva do pedido expirou ou está incompleta.")
        sale = Sale.objects.create(
            reference=f"WEB-{order.pk}", channel=order.channel,
            external_reference=order.external_reference,
            store_id=order.store_id, customer_id=order.customer_id,
            created_by_id=actor_id, total=order.total,
        )
        for item in items:
            reservation = reservations[item.pk]
            balance = StockBalance.objects.select_for_update().get(
                store_id=order.store_id, product_id=item.product_id,
            )
            if balance.quantity < reservation.quantity:
                raise ValueError(f"Saldo físico insuficiente para {item.product.sku}.")
            balance.quantity -= reservation.quantity
            balance.save(update_fields=("quantity", "updated_at"))
            SaleItem.objects.create(sale=sale, product_id=item.product_id,
                                    quantity=item.quantity, unit_price=item.unit_price,
                                    unit_cost_snapshot=item.product.cost_price,
                                    discount=item.discount)
            StockMovement.objects.create(
                product_id=item.product_id, store_id=order.store_id,
                kind=StockMovement.Kind.SALE, quantity_delta=-item.quantity,
                reference=sale.reference, reason=f"Pedido {order.channel}: {order.external_reference}",
                performed_by_id=actor_id,
            )
            reservation.status = StockReservation.Status.CONSUMED
            reservation.released_at = timezone.now()
            reservation.save(update_fields=("status", "released_at"))
        payment = SalePayment.objects.create(
            sale=sale, method=order.payment_method, amount=order.total,
            status=SalePayment.Status.RECEIVED,
        )
        from erp_varejo.modules.finance.ledger import record_sale_payment
        record_sale_payment(payment.pk, actor_id)
        from erp_varejo.modules.customers.loyalty import earn_for_sale
        earn_for_sale(sale, actor_id)
        order.sale = sale
        order.save(update_fields=("sale", "updated_at"))
        return sale.pk

    def set_order_payment(self, order_id, status, method, actor_id):
        SalesOrder.objects.filter(pk=order_id).update(
            payment_status=status, payment_method=method, updated_at=timezone.now(),
        )
        SalesOrderEvent.objects.create(
            order_id=order_id, kind=SalesOrderEvent.Kind.PAYMENT,
            payment_status=status, actor_id=actor_id,
            note=f"Forma: {method}" if method else "",
        )

    def expire_order_reservations(self, now):
        order_ids = list(SalesOrder.objects.filter(
            status=SalesOrder.Status.RESERVED,
            reservation_expires_at__lte=now,
        ).values_list("pk", flat=True))
        expired = 0
        for order_id in order_ids:
            order = SalesOrder.objects.select_for_update().filter(
                pk=order_id, status=SalesOrder.Status.RESERVED,
                reservation_expires_at__lte=now,
            ).first()
            if not order:
                continue
            self.release_order_reservations(order_id, expired=True)
            self.update_order_status(order_id, SalesOrder.Status.EXPIRED,
                                     actor_id=None, reservation_expires_at=None)
            expired += 1
        return expired
