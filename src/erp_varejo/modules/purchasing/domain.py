from decimal import Decimal


def validate_purchase_line(quantity: Decimal, unit_cost: Decimal) -> Decimal:
    if quantity <= 0:
        raise ValueError("A quantidade precisa ser positiva.")
    if unit_cost < 0:
        raise ValueError("O custo não pode ser negativo.")
    return quantity * unit_cost
