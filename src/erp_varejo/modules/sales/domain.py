from decimal import Decimal
from decimal import ROUND_HALF_UP


def validate_sale_line(quantity: Decimal, unit_price: Decimal, discount: Decimal) -> Decimal:
    if quantity <= 0:
        raise ValueError("A quantidade precisa ser positiva.")
    if discount < 0:
        raise ValueError("O desconto não pode ser negativo.")
    total = (quantity * unit_price - discount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if total < 0:
        raise ValueError("O desconto não pode exceder o valor do item.")
    return total


def validate_payment_split(total: Decimal, payments: list[dict], has_customer: bool) -> None:
    if not payments:
        raise ValueError("Informe ao menos uma forma de pagamento.")
    paid_total = Decimal("0")
    for payment in payments:
        amount = Decimal(payment["amount"])
        method = payment["method"]
        due_date = payment.get("due_date")
        if amount <= 0:
            raise ValueError("O valor de cada pagamento precisa ser maior que zero.")
        if method == "ON_ACCOUNT":
            if not has_customer:
                raise ValueError("Pagamento a prazo exige cliente identificado.")
            if due_date is None:
                raise ValueError("Pagamento a prazo exige data de vencimento.")
        elif due_date is not None:
            raise ValueError("Data de vencimento só é permitida para pagamento a prazo.")
        paid_total += amount
    if paid_total != total:
        raise ValueError(f"A soma dos pagamentos ({paid_total:.2f}) deve ser igual ao total da venda ({total:.2f}).")


def calculate_return_amount(sold_quantity: Decimal, unit_price: Decimal, discount: Decimal,
                            already_returned: Decimal, return_quantity: Decimal) -> Decimal:
    if return_quantity <= 0:
        raise ValueError("A quantidade devolvida precisa ser maior que zero.")
    if already_returned < 0 or already_returned + return_quantity > sold_quantity:
        raise ValueError("A quantidade devolvida excede o saldo disponível do item.")
    if sold_quantity <= 0:
        raise ValueError("O item original possui quantidade inválida.")
    net_total = (sold_quantity * unit_price - discount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if net_total < 0:
        raise ValueError("O total líquido do item original é inválido.")
    cents = Decimal("0.01")
    before = (net_total * already_returned / sold_quantity).quantize(cents, rounding=ROUND_HALF_UP)
    returned_total = already_returned + return_quantity
    after = (net_total if returned_total == sold_quantity else
             (net_total * returned_total / sold_quantity).quantize(cents, rounding=ROUND_HALF_UP))
    return after - before
