from decimal import Decimal, ROUND_HALF_UP

from .domain import validate_purchase_line
from .ports import PurchasingPort


class PurchaseRuleViolation(Exception):
    pass


class PurchaseNotFound(Exception):
    pass


def create_purchase_order(*, port: PurchasingPort, reference: str, supplier_id: int,
                          store_id: int, due_date, items: list[dict], actor_id: int) -> int:
    if not items:
        raise PurchaseRuleViolation("O pedido precisa conter ao menos um item.")
    prepared = []
    total = Decimal("0")
    for item in items:
        quantity = Decimal(item["quantity"])
        unit_cost = Decimal(item["unit_cost"])
        try:
            line_total = validate_purchase_line(quantity, unit_cost)
        except ValueError as exc:
            raise PurchaseRuleViolation(str(exc)) from exc
        if not port.active_product_exists(item["product_id"], store_id):
            raise PurchaseRuleViolation(f"Produto {item['product_id']} inexistente ou inativo.")
        prepared.append((item["product_id"], quantity, unit_cost))
        total += line_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    with port.transaction():
        order_id = port.create_order(reference, supplier_id, store_id, due_date, actor_id)
        for product_id, quantity, unit_cost in prepared:
            port.add_order_item(order_id, product_id, quantity, unit_cost)
        port.set_order_total(order_id, total)
    return order_id


def receive_purchase_order(*, port: PurchasingPort, order_id: int, actor_id: int,
                           items: list[dict], account_id: int, cost_center_id: int | None,
                           idempotency_key: str) -> int:
    with port.transaction():
        order = port.lock_order_for_receipt(order_id)
        if order is None:
            raise PurchaseNotFound("Pedido de compra não encontrado.")
        existing = port.find_receipt_by_idempotency(idempotency_key)
        if existing:
            if existing[0] != order_id:
                raise PurchaseRuleViolation("A chave de idempotência já foi usada em outro pedido.")
            return existing[1]
        if order.status not in ("OPEN", "PARTIALLY_RECEIVED"):
            raise PurchaseRuleViolation("Somente pedidos abertos ou parcialmente recebidos podem receber mais itens.")
        if not account_id:
            raise PurchaseRuleViolation("Configure ou selecione a conta contábil para o recebimento.")
        item_by_id = {item.order_item_id: item for item in order.items}
        requested_ids = [entry["order_item_id"] for entry in items]
        if len(requested_ids) != len(set(requested_ids)):
            raise PurchaseRuleViolation("Cada item do pedido deve aparecer uma única vez no recebimento.")
        prepared = []
        total = Decimal("0.00")
        for entry in items:
            item = item_by_id.get(entry["order_item_id"])
            if item is None:
                raise PurchaseRuleViolation("Um dos itens não pertence a este pedido.")
            quantity = Decimal(entry["quantity"])
            remaining = item.quantity - item.received_quantity
            if quantity < 0 or quantity > remaining:
                raise PurchaseRuleViolation(
                    f"Quantidade inválida para o item #{item.order_item_id}; saldo a receber: {remaining}."
                )
            if quantity:
                prepared.append((item, quantity, str(entry.get("note", "")).strip()))
                total += (quantity * item.unit_cost).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP,
                )
        if not prepared:
            raise PurchaseRuleViolation("Informe uma quantidade maior que zero para pelo menos um item.")

        receipt_number = port.next_receipt_number(order.id)
        reference = f"REC-{order.id}-{receipt_number:04d}"
        receipt_id = port.create_receipt(
            order.id, reference, idempotency_key, account_id, cost_center_id, total, actor_id,
        )
        for item, quantity, note in prepared:
            port.add_receipt_item(receipt_id, item.order_item_id, quantity, item.unit_cost, note)
            port.increase_stock(item.product_id, order.store_id, quantity, reference, actor_id)
            port.update_item_received_quantity(item.order_item_id, item.received_quantity + quantity)
        all_received = all(
            item.received_quantity + next((qty for candidate, qty, _ in prepared
                                           if candidate.order_item_id == item.order_item_id), Decimal("0"))
            >= item.quantity for item in order.items
        )
        new_status = "RECEIVED" if all_received else "PARTIALLY_RECEIVED"
        port.mark_order_received(order.id, actor_id, new_status)
        payable_id = port.create_payable(
            order.supplier_id, order.store_id, f"PURCHASE-{reference}", total, order.due_date,
        )
        port.link_receipt_payable(receipt_id, payable_id)
    return receipt_id
