from decimal import Decimal


def validate_adjustment(current_quantity: Decimal, quantity_delta: Decimal, reason: str) -> Decimal:
    if quantity_delta == 0:
        raise ValueError("O ajuste precisa alterar o saldo.")
    if not reason.strip():
        raise ValueError("Informe o motivo do ajuste.")
    new_quantity = current_quantity + quantity_delta
    if new_quantity < 0:
        raise ValueError("O ajuste não pode deixar o estoque negativo.")
    return new_quantity
