from django.db import models
from django.db.models import Q

from erp_varejo.modules.catalog.models import Product
from erp_varejo.modules.workspaces.models import Workspace


class Store(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="stores")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=32)
    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    address_line = models.CharField(max_length=180, blank=True)
    address_number = models.CharField(max_length=20, blank=True)
    address_complement = models.CharField(max_length=100, blank=True)
    neighborhood = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=2, blank=True)
    postal_code = models.CharField(max_length=9, blank=True)
    timezone = models.CharField(max_length=64, default="America/Sao_Paulo")
    active = models.BooleanField(default=True)
    is_demo = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("workspace", "code"), name="uniq_store_code_workspace")]

    def save(self, *args, **kwargs):
        self.is_demo = self.workspace.is_demo
        self.code = self.code.strip().upper()
        self.state = self.state.strip().upper()
        self.postal_code = self.postal_code.strip()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"is_demo"}
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class StockBalance(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_balances")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="stock_balances")
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("product", "store"), name="uniq_stock_product_store"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="stock_quantity_nonnegative"),
        ]
        permissions = [("adjust_stockbalance", "Can adjust inventory balances")]


class StockMovement(models.Model):
    class Kind(models.TextChoices):
        RECEIPT = "RECEIPT", "Entrada"
        SALE = "SALE", "Venda"
        RETURN = "RETURN", "Retorno"
        ADJUSTMENT = "ADJUSTMENT", "Ajuste"
        TRANSFER_OUT = "TRANSFER_OUT", "Transferência enviada"
        TRANSFER_IN = "TRANSFER_IN", "Transferência recebida"
        INVENTORY_COUNT = "INVENTORY_COUNT", "Inventário"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_movements")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="stock_movements")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    quantity_delta = models.DecimalField(max_digits=14, decimal_places=3)
    reference = models.CharField(max_length=64)
    reason = models.CharField(max_length=240, blank=True)
    performed_by = models.ForeignKey("auth.User", null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name="stock_movements")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class StockTransfer(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Rascunho"
        IN_TRANSIT = "IN_TRANSIT", "Em trânsito"
        RECEIVED = "RECEIVED", "Recebida"
        DIVERGENT = "DIVERGENT", "Recebida com divergência"
        CANCELLED = "CANCELLED", "Cancelada"

    reference = models.CharField(max_length=64, unique=True)
    source_store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="transfers_sent")
    destination_store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="transfers_received")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    notes = models.CharField(max_length=240, blank=True)
    created_by = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL, related_name="stock_transfers_created")
    dispatched_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="stock_transfers_dispatched")
    received_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="stock_transfers_received")
    created_at = models.DateTimeField(auto_now_add=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        permissions = [("dispatch_stocktransfer", "Can dispatch stock transfers"),
                       ("receive_stocktransfer", "Can receive stock transfers"),
                       ("cancel_stocktransfer", "Can cancel draft stock transfers")]


class StockTransferItem(models.Model):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="transfer_items")
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    received_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    discrepancy_reason = models.CharField(max_length=240, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("transfer", "product"), name="uniq_transfer_product"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="transfer_quantity_positive"),
            models.CheckConstraint(condition=Q(received_quantity__gte=0), name="transfer_received_nonnegative"),
            models.CheckConstraint(condition=Q(received_quantity__lte=models.F("quantity")), name="transfer_received_lte_sent"),
        ]


class InventoryCount(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Em contagem"
        COMPLETED = "COMPLETED", "Concluído"
        CANCELLED = "CANCELLED", "Cancelado"

    reference = models.CharField(max_length=64, unique=True)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="inventory_counts")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    notes = models.CharField(max_length=240, blank=True)
    created_by = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL, related_name="inventory_counts_created")
    completed_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="inventory_counts_completed")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        permissions = [
            ("complete_inventorycount", "Can complete an inventory count"),
            ("cancel_inventorycount", "Can cancel an inventory count"),
        ]


class InventoryCountItem(models.Model):
    count = models.ForeignKey(InventoryCount, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="inventory_count_items")
    expected_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    counted_quantity = models.DecimalField(max_digits=14, decimal_places=3)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("count", "product"), name="uniq_inventory_count_product"),
            models.CheckConstraint(condition=Q(expected_quantity__gte=0), name="count_expected_nonnegative"),
            models.CheckConstraint(condition=Q(counted_quantity__gte=0), name="counted_quantity_nonnegative"),
        ]
