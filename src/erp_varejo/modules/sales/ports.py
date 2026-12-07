from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class SellableProduct:
    id: int
    sku: str
    unit_price: Decimal
    unit_cost: Decimal


@dataclass(frozen=True)
class SaleForCancellation:
    id: int
    reference: str
    status: str
    store_id: int
    items: list[tuple[int, Decimal]]
    received_payments: list[tuple[int, Decimal]]


@dataclass(frozen=True)
class ReturnableItem:
    sale_item_id: int
    product_id: int
    sold_quantity: Decimal
    unit_price: Decimal
    discount: Decimal
    already_returned: Decimal


@dataclass(frozen=True)
class ReturnablePayment:
    payment_id: int
    amount: Decimal
    already_refunded: Decimal
    status: str


@dataclass(frozen=True)
class ReturnableReceivable:
    receivable_id: int
    balance: Decimal


@dataclass(frozen=True)
class SaleForReturn:
    id: int
    reference: str
    status: str
    store_id: int
    items: list[ReturnableItem]
    payments: list[ReturnablePayment]
    receivables: list[ReturnableReceivable]


@dataclass(frozen=True)
class OrderSnapshot:
    id: int
    status: str
    fulfillment: str
    payment_status: str
    reservation_expires_at: object | None
    store_id: int


class SalesPort(Protocol):
    def transaction(self) -> AbstractContextManager: ...
    def get_active_product(self, product_id: int, store_id: int) -> SellableProduct | None: ...
    def lock_stock_quantity(self, product_id: int, store_id: int) -> Decimal | None: ...
    def create_sale(self, reference: str, store_id: int, customer_id: int | None,
                    actor_id: int) -> int: ...
    def add_sale_item(self, sale_id: int, product_id: int, quantity: Decimal,
                      unit_price: Decimal, unit_cost: Decimal, discount: Decimal) -> None: ...
    def decrease_stock(self, product_id: int, store_id: int, quantity: Decimal,
                        reference: str, actor_id: int) -> None: ...
    def set_sale_total(self, sale_id: int, total: Decimal) -> None: ...
    def add_sale_payment(self, sale_id: int, method: str, amount: Decimal,
                         due_date: date | None) -> int: ...
    def create_receivable(self, customer_id: int | None, store_id: int, reference: str,
                          amount: Decimal, due_date: date) -> int: ...
    def link_payment_receivable(self, payment_id: int, receivable_id: int) -> None: ...
    def award_loyalty_points(self, sale_id: int, actor_id: int) -> None: ...
    def reverse_loyalty_for_cancellation(self, sale_id: int, actor_id: int) -> None: ...
    def lock_sale_for_cancellation(self, sale_id: int) -> SaleForCancellation | None: ...
    def restore_stock(self, product_id: int, store_id: int, quantity: Decimal,
                      reference: str, reason: str, actor_id: int) -> None: ...
    def cancel_open_receivables(self, sale_id: int) -> None: ...
    def create_refund(self, payment_id: int, amount: Decimal, reason: str,
                      actor_id: int, return_id: int | None = None) -> None: ...
    def mark_sale_cancelled(self, sale_id: int, reason: str, actor_id: int) -> None: ...
    def lock_sale_for_return(self, sale_id: int) -> SaleForReturn | None: ...
    def create_return(self, sale_id: int, reason: str, total_amount: Decimal,
                      credited_amount: Decimal, refund_amount: Decimal, actor_id: int) -> tuple[int, str]: ...
    def add_return_item(self, return_id: int, sale_item_id: int,
                        quantity: Decimal, amount: Decimal) -> None: ...
    def apply_receivable_credit(self, receivable_id: int, reference: str, amount: Decimal,
                                reason: str, actor_id: int) -> None: ...
    def reverse_loyalty_for_return(self, return_id: int, actor_id: int) -> None: ...


class SalesOrderPort(Protocol):
    def transaction(self) -> AbstractContextManager: ...
    def create_order(self, *, workspace_id: int, store_id: int, customer_id: int | None,
                     channel: str, external_reference: str, fulfillment: str,
                     delivery_address: dict, items: list[dict], total, actor_id: int) -> int: ...
    def lock_order(self, order_id: int) -> OrderSnapshot | None: ...
    def reserve_order_stock(self, order_id: int, expires_at, actor_id: int) -> None: ...
    def keep_order_reservations(self, order_id: int) -> None: ...
    def update_order_status(self, order_id: int, status: str, *, actor_id: int | None = None, **fields) -> None: ...
    def release_order_reservations(self, order_id: int, *, expired: bool = False) -> None: ...
    def finalize_order(self, order_id: int, actor_id: int) -> int: ...
    def set_order_payment(self, order_id: int, status: str, method: str, actor_id: int) -> None: ...
    def expire_order_reservations(self, now) -> int: ...
