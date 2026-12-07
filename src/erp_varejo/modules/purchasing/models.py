import uuid
from django.db import models
from django.db.models import F, Q

from erp_varejo.modules.catalog.models import Product
from erp_varejo.modules.inventory.models import Store
from erp_varejo.modules.suppliers.models import Supplier
from erp_varejo.modules.workspaces.models import Workspace


class PurchaseOrder(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Aberta"
        PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED", "Recebida parcialmente"
        RECEIVED = "RECEIVED", "Recebida"
        CANCELLED = "CANCELLED", "Cancelada"

    reference = models.CharField(max_length=64, unique=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="purchase_orders")
    created_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="created_purchase_orders")
    received_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="received_purchase_orders")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    due_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [("receive_purchaseorder", "Can receive purchase orders")]


class PurchaseOrderItem(models.Model):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    received_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(received_quantity__gte=0),
                                   name="purchase_item_received_nonnegative"),
            models.CheckConstraint(condition=Q(received_quantity__lte=F("quantity")),
                                   name="purchase_item_received_lte_ordered"),
        ]

    @property
    def line_total(self):
        return self.quantity * self.unit_cost

    @property
    def remaining_quantity(self):
        return self.quantity - self.received_quantity


class PurchaseReceivingSettings(models.Model):
    workspace = models.OneToOneField(Workspace, on_delete=models.PROTECT,
                                     related_name="purchase_receiving_settings")
    default_account = models.ForeignKey("finance.ChartOfAccount", null=True, blank=True,
                                        on_delete=models.PROTECT, related_name="purchase_receiving_settings")
    default_cost_center = models.ForeignKey("finance.CostCenter", null=True, blank=True,
                                            on_delete=models.PROTECT, related_name="purchase_receiving_settings")
    updated_at = models.DateTimeField(auto_now=True)


class PurchaseReceipt(models.Model):
    reference = models.CharField(max_length=64, unique=True)
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True)
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    account = models.ForeignKey("finance.ChartOfAccount", on_delete=models.PROTECT,
                                related_name="purchase_receipts")
    cost_center = models.ForeignKey("finance.CostCenter", null=True, blank=True,
                                    on_delete=models.PROTECT, related_name="purchase_receipts")
    payable = models.ForeignKey("finance.Payable", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="purchase_receipts")
    total = models.DecimalField(max_digits=12, decimal_places=2)
    received_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="purchase_receipts")
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-received_at", "-pk")


class PurchaseReceiptItem(models.Model):
    receipt = models.ForeignKey(PurchaseReceipt, on_delete=models.CASCADE, related_name="items")
    order_item = models.ForeignKey(PurchaseOrderItem, on_delete=models.PROTECT,
                                   related_name="receipt_items")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=240, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("receipt", "order_item"), name="uniq_receipt_order_item"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="receipt_item_quantity_positive"),
        ]
