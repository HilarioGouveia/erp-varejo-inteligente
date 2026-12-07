from decimal import Decimal

from .domain import calculate_return_amount, validate_payment_split, validate_sale_line
from .ports import SalesPort


class SaleRuleViolation(Exception):
    pass


class SaleNotFound(Exception):
    pass


def checkout(*, port: SalesPort, reference: str, store_id: int,
             customer_id: int | None, items: list[dict], payments: list[dict], actor_id: int) -> int:
    if not items:
        raise SaleRuleViolation("A venda precisa conter ao menos um item.")
    total = Decimal("0")
    prepared = []
    requested_by_product = {}
    with port.transaction():
        for item in items:
            product = port.get_active_product(item["product_id"], store_id)
            if product is None:
                raise SaleRuleViolation(f"Produto {item['product_id']} inexistente ou inativo.")
            quantity = Decimal(item["quantity"])
            discount = Decimal(item.get("discount", "0"))
            try:
                line_total = validate_sale_line(quantity, product.unit_price, discount)
            except ValueError as exc:
                raise SaleRuleViolation(str(exc)) from exc
            stock = port.lock_stock_quantity(product.id, store_id)
            if stock is None or stock < quantity:
                raise SaleRuleViolation(f"Estoque insuficiente para {product.sku}.")
            prepared.append((product, quantity, discount))
            requested_by_product[product.id] = requested_by_product.get(product.id, Decimal("0")) + quantity
            total += line_total

        for product_id, requested_quantity in requested_by_product.items():
            stock = port.lock_stock_quantity(product_id, store_id)
            if stock is None or stock < requested_quantity:
                product = next(p for p, _, _ in prepared if p.id == product_id)
                raise SaleRuleViolation(f"Estoque insuficiente para {product.sku}.")

        try:
            validate_payment_split(total, payments, has_customer=customer_id is not None)
        except ValueError as exc:
            raise SaleRuleViolation(str(exc)) from exc

        sale_id = port.create_sale(reference, store_id, customer_id, actor_id)
        for product, quantity, discount in prepared:
            port.add_sale_item(sale_id, product.id, quantity, product.unit_price,
                               product.unit_cost, discount)
            port.decrease_stock(product.id, store_id, quantity, reference, actor_id)
        port.set_sale_total(sale_id, total)
        for index, payment in enumerate(payments, start=1):
            due_date = payment.get("due_date")
            payment_id = port.add_sale_payment(sale_id, payment["method"], payment["amount"], due_date)
            if payment["method"] == "ON_ACCOUNT":
                receivable_id = port.create_receivable(customer_id, store_id, f"R-{reference}-{index}",
                                                       payment["amount"], due_date)
                port.link_payment_receivable(payment_id, receivable_id)
        port.award_loyalty_points(sale_id, actor_id)
    return sale_id


def cancel_sale(*, port: SalesPort, sale_id: int, reason: str, actor_id: int) -> int:
    if not reason.strip():
        raise SaleRuleViolation("Informe o motivo do cancelamento.")
    with port.transaction():
        sale = port.lock_sale_for_cancellation(sale_id)
        if sale is None:
            raise SaleNotFound("Venda não encontrada.")
        if sale.status != "COMPLETED":
            raise SaleRuleViolation("Somente vendas concluídas podem ser canceladas.")
        for product_id, quantity in sale.items:
            port.restore_stock(product_id, sale.store_id, quantity,
                               f"CANCEL-{sale.reference}", reason.strip(), actor_id)
        port.cancel_open_receivables(sale.id)
        for payment_id, amount in sale.received_payments:
            port.create_refund(payment_id, amount, reason.strip(), actor_id)
        port.mark_sale_cancelled(sale.id, reason.strip(), actor_id)
        port.reverse_loyalty_for_cancellation(sale.id, actor_id)
    return sale.id


def return_sale(*, port: SalesPort, sale_id: int, reason: str,
                items: list[dict], actor_id: int) -> int:
    if not reason.strip():
        raise SaleRuleViolation("Informe o motivo da devolução.")
    if not items:
        raise SaleRuleViolation("Informe ao menos um item para devolver.")
    item_ids = [item["sale_item_id"] for item in items]
    if len(item_ids) != len(set(item_ids)):
        raise SaleRuleViolation("Cada item da venda deve aparecer uma única vez na devolução.")

    with port.transaction():
        sale = port.lock_sale_for_return(sale_id)
        if sale is None:
            raise SaleNotFound("Venda não encontrada.")
        if sale.status != "COMPLETED":
            raise SaleRuleViolation("Devoluções só podem ser registradas em vendas concluídas.")

        available_items = {item.sale_item_id: item for item in sale.items}
        prepared = []
        total_amount = Decimal("0")
        for item in items:
            original = available_items.get(item["sale_item_id"])
            if original is None:
                raise SaleRuleViolation("O item informado não pertence a esta venda.")
            quantity = Decimal(item["quantity"])
            try:
                amount = calculate_return_amount(original.sold_quantity, original.unit_price,
                                                 original.discount, original.already_returned, quantity)
            except ValueError as exc:
                raise SaleRuleViolation(str(exc)) from exc
            prepared.append((original, quantity, amount))
            total_amount += amount

        credit_allocations = []
        credit_remaining = total_amount
        for receivable in sale.receivables:
            allocation = min(credit_remaining, receivable.balance)
            if allocation > 0:
                credit_allocations.append((receivable.receivable_id, allocation))
                credit_remaining -= allocation
            if credit_remaining == 0:
                break
        credited_amount = total_amount - credit_remaining

        refund_allocations = []
        refund_remaining = credit_remaining
        for payment in sale.payments:
            if payment.status != "RECEIVED":
                continue
            refundable = payment.amount - payment.already_refunded
            allocation = min(refund_remaining, refundable)
            if allocation > 0:
                refund_allocations.append((payment.payment_id, allocation))
                refund_remaining -= allocation
            if refund_remaining == 0:
                break
        if refund_remaining > 0:
            raise SaleRuleViolation("Não há saldo financeiro disponível para alocar o reembolso integral.")

        return_id, return_reference = port.create_return(
            sale.id, reason.strip(), total_amount, credited_amount,
            total_amount - credited_amount, actor_id)
        for original, quantity, amount in prepared:
            port.add_return_item(return_id, original.sale_item_id, quantity, amount)
            port.restore_stock(original.product_id, sale.store_id, quantity,
                               return_reference, reason.strip(), actor_id)
        for receivable_id, amount in credit_allocations:
            port.apply_receivable_credit(receivable_id, return_reference, amount,
                                         reason.strip(), actor_id)
        for payment_id, amount in refund_allocations:
            port.create_refund(payment_id, amount, reason.strip(), actor_id, return_id=return_id)
        port.reverse_loyalty_for_return(return_id, actor_id)
    return return_id
