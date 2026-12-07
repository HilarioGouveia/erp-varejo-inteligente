from decimal import Decimal

from .domain import validate_adjustment
from .ports import InventoryPort


class InventoryRuleViolation(Exception):
    pass


def adjust_stock(*, port: InventoryPort, product_id: int, store_id: int,
                 quantity_delta: Decimal, reason: str, actor_id: int) -> int:
    if not port.active_product_and_store(product_id, store_id):
        raise InventoryRuleViolation("Produto ou loja inexistente/inativo.")
    with port.transaction():
        current = port.lock_stock_quantity(product_id, store_id)
        try:
            new_quantity = validate_adjustment(current, quantity_delta, reason)
        except ValueError as exc:
            raise InventoryRuleViolation(str(exc)) from exc
        return port.record_adjustment(product_id, store_id, quantity_delta,
                                      new_quantity, reason.strip(), actor_id)
