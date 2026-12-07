from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .domain import validate_sale_line
from .models import SalesOrder
from .ports import SalesOrderPort


class SalesOrderRuleViolation(Exception):
    pass


class SalesOrderNotFound(Exception):
    pass


def create_sales_order(*, port: SalesOrderPort, workspace_id: int, store_id: int,
                       customer_id: int | None, channel: str, external_reference: str,
                       fulfillment: str, delivery_address: dict,
                       items: list[dict], actor_id: int) -> int:
    if not items:
        raise SalesOrderRuleViolation("O pedido precisa conter ao menos um item.")
    total = 0
    for item in items:
        try:
            total += validate_sale_line(item["quantity"], item["unit_price"], item["discount"])
        except ValueError as exc:
            raise SalesOrderRuleViolation(str(exc)) from exc
    if total <= 0:
        raise SalesOrderRuleViolation("O total do pedido precisa ser maior que zero.")
    with port.transaction():
        return port.create_order(
            workspace_id=workspace_id, store_id=store_id, customer_id=customer_id,
            channel=channel, external_reference=external_reference.strip(),
            fulfillment=fulfillment, delivery_address=delivery_address,
            items=items, total=total, actor_id=actor_id,
        )


def reserve_order(*, port: SalesOrderPort, order_id: int, actor_id: int) -> None:
    with port.transaction():
        order = port.lock_order(order_id)
        if order is None:
            raise SalesOrderNotFound("Pedido não encontrado.")
        if order.status != SalesOrder.Status.NEW:
            raise SalesOrderRuleViolation("Somente pedidos novos podem reservar estoque.")
        minutes = max(1, int(getattr(settings, "ORDER_RESERVATION_MINUTES", 30)))
        expires_at = timezone.now() + timedelta(minutes=minutes)
        try:
            port.reserve_order_stock(order_id, expires_at, actor_id)
        except ValueError as exc:
            raise SalesOrderRuleViolation(str(exc)) from exc
        port.update_order_status(order_id, SalesOrder.Status.RESERVED,
                                 actor_id=actor_id, reservation_expires_at=expires_at)


def prepare_order(*, port: SalesOrderPort, order_id: int, actor_id: int) -> None:
    with port.transaction():
        order = port.lock_order(order_id)
        if order is None:
            raise SalesOrderNotFound("Pedido não encontrado.")
        if order.status != SalesOrder.Status.RESERVED:
            raise SalesOrderRuleViolation("Somente pedidos reservados podem entrar em separação.")
        if order.reservation_expires_at and order.reservation_expires_at <= timezone.now():
            port.release_order_reservations(order_id, expired=True)
            port.update_order_status(order_id, SalesOrder.Status.EXPIRED,
                                     actor_id=actor_id, reservation_expires_at=None)
            return
        port.keep_order_reservations(order_id)
        port.update_order_status(order_id, SalesOrder.Status.PREPARING,
                                 actor_id=actor_id, reservation_expires_at=None)


def fulfill_order(*, port: SalesOrderPort, order_id: int, actor_id: int) -> None:
    with port.transaction():
        order = port.lock_order(order_id)
        if order is None:
            raise SalesOrderNotFound("Pedido não encontrado.")
        if order.status != SalesOrder.Status.PREPARING:
            raise SalesOrderRuleViolation("Somente pedidos em separação podem avançar para atendimento.")
        next_status = (SalesOrder.Status.READY_FOR_PICKUP
                       if order.fulfillment == SalesOrder.Fulfillment.PICKUP
                       else SalesOrder.Status.OUT_FOR_DELIVERY)
        port.update_order_status(order_id, next_status, actor_id=actor_id)


def complete_order(*, port: SalesOrderPort, order_id: int, actor_id: int) -> int:
    with port.transaction():
        order = port.lock_order(order_id)
        if order is None:
            raise SalesOrderNotFound("Pedido não encontrado.")
        expected = (SalesOrder.Status.READY_FOR_PICKUP
                    if order.fulfillment == SalesOrder.Fulfillment.PICKUP
                    else SalesOrder.Status.OUT_FOR_DELIVERY)
        if order.status != expected:
            raise SalesOrderRuleViolation("O pedido ainda não está pronto para conclusão.")
        if order.payment_status != SalesOrder.PaymentStatus.PAID:
            raise SalesOrderRuleViolation("Confirme o pagamento antes de concluir o pedido.")
        try:
            sale_id = port.finalize_order(order_id, actor_id)
        except ValueError as exc:
            raise SalesOrderRuleViolation(str(exc)) from exc
        port.update_order_status(order_id, SalesOrder.Status.COMPLETED,
                                 actor_id=actor_id, completed_at=timezone.now(), reservation_expires_at=None)
        return sale_id


def cancel_order(*, port: SalesOrderPort, order_id: int, reason: str, actor_id: int) -> None:
    if not reason.strip():
        raise SalesOrderRuleViolation("Informe o motivo do cancelamento.")
    with port.transaction():
        order = port.lock_order(order_id)
        if order is None:
            raise SalesOrderNotFound("Pedido não encontrado.")
        cancellable = {
            SalesOrder.Status.NEW, SalesOrder.Status.RESERVED,
            SalesOrder.Status.PREPARING, SalesOrder.Status.READY_FOR_PICKUP,
        }
        if order.status not in cancellable:
            raise SalesOrderRuleViolation("Este pedido não pode ser cancelado no estado atual.")
        if order.payment_status == SalesOrder.PaymentStatus.PAID:
            raise SalesOrderRuleViolation(
                "O pedido já está pago. A integração de reembolso de pedidos de canal ainda precisa ser configurada."
            )
        port.release_order_reservations(order_id)
        port.update_order_status(order_id, SalesOrder.Status.CANCELLED,
                                 actor_id=actor_id,
                                 cancellation_reason=reason.strip(),
                                 cancelled_at=timezone.now(), reservation_expires_at=None)


def record_order_payment(*, port: SalesOrderPort, order_id: int,
                         status: str, method: str, actor_id: int) -> None:
    with port.transaction():
        order = port.lock_order(order_id)
        if order is None:
            raise SalesOrderNotFound("Pedido não encontrado.")
        if order.status in (SalesOrder.Status.COMPLETED, SalesOrder.Status.CANCELLED,
                            SalesOrder.Status.EXPIRED):
            raise SalesOrderRuleViolation("O pagamento não pode ser alterado neste estado do pedido.")
        if (order.payment_status == SalesOrder.PaymentStatus.PAID
                and status != SalesOrder.PaymentStatus.PAID):
            raise SalesOrderRuleViolation("Um pagamento confirmado não pode ser revertido sem um fluxo de reembolso.")
        if status == SalesOrder.PaymentStatus.PAID and not method:
            raise SalesOrderRuleViolation("Informe a forma de pagamento confirmada.")
        if method == "ON_ACCOUNT":
            raise SalesOrderRuleViolation("Pagamento a prazo ainda não está habilitado para pedidos de canal.")
        port.set_order_payment(order_id, status, method, actor_id)


def expire_reservations(*, port: SalesOrderPort) -> int:
    with port.transaction():
        return port.expire_order_reservations(timezone.now())
