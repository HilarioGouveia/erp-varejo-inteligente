from django.db import transaction

from erp_varejo.modules.catalog.models import Product
from erp_varejo.modules.finance.models import Payable
from erp_varejo.modules.inventory.models import StockBalance, StockMovement, Store

from .models import PurchaseOrder, PurchaseOrderItem, PurchaseReceipt, PurchaseReceiptItem
from .ports import PurchaseForReceipt, ReceiptLine


class DjangoPurchasingAdapter:
    def transaction(self):
        return transaction.atomic()

    def active_product_exists(self, product_id, store_id):
        from erp_varejo.modules.inventory.models import Store
        store = Store.objects.filter(pk=store_id).only("workspace_id").first()
        return Product.objects.filter(
            pk=product_id, active=True, workspace_id=store.workspace_id if store else None,
        ).exists()

    def create_order(self, reference, supplier_id, store_id, due_date, actor_id):
        return PurchaseOrder.objects.create(reference=reference, supplier_id=supplier_id,
                                            store_id=store_id, due_date=due_date,
                                            created_by_id=actor_id).pk

    def add_order_item(self, order_id, product_id, quantity, unit_cost):
        PurchaseOrderItem.objects.create(order_id=order_id, product_id=product_id,
                                         quantity=quantity, unit_cost=unit_cost)

    def set_order_total(self, order_id, total):
        PurchaseOrder.objects.filter(pk=order_id).update(total=total)

    def lock_order_for_receipt(self, order_id):
        order = (PurchaseOrder.objects.select_for_update().select_related("supplier", "store")
                 .prefetch_related("items").filter(pk=order_id).first())
        if order is None:
            return None
        return PurchaseForReceipt(
            id=order.pk, reference=order.reference, supplier_id=order.supplier_id,
            store_id=order.store_id, due_date=order.due_date, status=order.status,
            total=order.total,
            items=[ReceiptLine(order_item_id=line.pk, product_id=line.product_id,
                               quantity=line.quantity, received_quantity=line.received_quantity,
                               unit_cost=line.unit_cost)
                   for line in order.items.all()],
        )

    def find_receipt_by_idempotency(self, idempotency_key):
        receipt = PurchaseReceipt.objects.filter(idempotency_key=idempotency_key).values_list(
            "order_id", "pk",
        ).first()
        return receipt

    def next_receipt_number(self, order_id):
        return PurchaseReceipt.objects.filter(order_id=order_id).count() + 1

    def create_receipt(self, order_id, reference, idempotency_key, account_id,
                       cost_center_id, total, actor_id):
        return PurchaseReceipt.objects.create(
            order_id=order_id, reference=reference, idempotency_key=idempotency_key,
            account_id=account_id, cost_center_id=cost_center_id, total=total,
            received_by_id=actor_id,
        ).pk

    def add_receipt_item(self, receipt_id, order_item_id, quantity, unit_cost, note=""):
        PurchaseReceiptItem.objects.create(
            receipt_id=receipt_id, order_item_id=order_item_id,
            quantity=quantity, unit_cost=unit_cost, note=note,
        )

    def update_item_received_quantity(self, order_item_id, received_quantity):
        PurchaseOrderItem.objects.filter(pk=order_item_id).update(received_quantity=received_quantity)

    def increase_stock(self, product_id, store_id, quantity, reference, actor_id):
        Store.objects.select_for_update().get(pk=store_id)
        balance, _ = StockBalance.objects.select_for_update().get_or_create(
            product_id=product_id, store_id=store_id, defaults={"quantity": 0})
        balance.quantity += quantity
        balance.save(update_fields=("quantity", "updated_at"))
        StockMovement.objects.create(product_id=product_id, store_id=store_id,
                                     kind=StockMovement.Kind.RECEIPT,
                                     quantity_delta=quantity, reference=reference,
                                     performed_by_id=actor_id)

    def mark_order_received(self, order_id, actor_id, status):
        PurchaseOrder.objects.filter(pk=order_id).update(status=status, received_by_id=actor_id)

    def create_payable(self, supplier_id, store_id, reference, amount, due_date):
        payable = Payable.objects.create(supplier_id=supplier_id, store_id=store_id, reference=reference,
                                         amount=amount, due_date=due_date)
        return payable.pk

    def link_receipt_payable(self, receipt_id, payable_id):
        PurchaseReceipt.objects.filter(pk=receipt_id).update(payable_id=payable_id)
