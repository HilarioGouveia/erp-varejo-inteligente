from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class ReceiptLine:
    order_item_id: int
    product_id: int
    quantity: Decimal
    received_quantity: Decimal
    unit_cost: Decimal


@dataclass(frozen=True)
class PurchaseForReceipt:
    id: int
    reference: str
    supplier_id: int
    store_id: int
    due_date: date
    status: str
    total: Decimal
    items: list[ReceiptLine]


class PurchasingPort(Protocol):
    def transaction(self) -> AbstractContextManager: ...
    def active_product_exists(self, product_id: int, store_id: int) -> bool: ...
    def create_order(self, reference: str, supplier_id: int, store_id: int,
                     due_date: date, actor_id: int) -> int: ...
    def add_order_item(self, order_id: int, product_id: int,
                       quantity: Decimal, unit_cost: Decimal) -> None: ...
    def set_order_total(self, order_id: int, total: Decimal) -> None: ...
    def lock_order_for_receipt(self, order_id: int) -> PurchaseForReceipt | None: ...
    def next_receipt_number(self, order_id: int) -> int: ...
    def find_receipt_by_idempotency(self, idempotency_key: str) -> tuple[int, int] | None: ...
    def create_receipt(self, order_id: int, reference: str, idempotency_key: str,
                       account_id: int, cost_center_id: int | None, total: Decimal,
                       actor_id: int) -> int: ...
    def add_receipt_item(self, receipt_id: int, order_item_id: int, quantity: Decimal,
                         unit_cost: Decimal, note: str = "") -> None: ...
    def update_item_received_quantity(self, order_item_id: int, received_quantity: Decimal) -> None: ...
    def increase_stock(self, product_id: int, store_id: int, quantity: Decimal,
                       reference: str, actor_id: int) -> None: ...
    def mark_order_received(self, order_id: int, actor_id: int, status: str) -> None: ...
    def create_payable(self, supplier_id: int, store_id: int, reference: str,
                       amount: Decimal, due_date: date) -> int: ...
    def link_receipt_payable(self, receipt_id: int, payable_id: int) -> None: ...
