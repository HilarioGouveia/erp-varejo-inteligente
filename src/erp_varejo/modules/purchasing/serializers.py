from decimal import Decimal
import uuid

from rest_framework import serializers

from .models import PurchaseOrder, PurchaseOrderItem, PurchaseReceipt, PurchaseReceiptItem


class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    remaining_quantity = serializers.DecimalField(max_digits=12, decimal_places=3, read_only=True)

    class Meta:
        model = PurchaseOrderItem
        fields = ("id", "product", "product_sku", "product_name", "quantity", "received_quantity",
                  "remaining_quantity", "unit_cost")
        read_only_fields = ("id",)


class PurchaseReceiptItemSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="order_item.product.sku", read_only=True)
    product_name = serializers.CharField(source="order_item.product.name", read_only=True)
    purchase_order_item_id = serializers.IntegerField(source="order_item_id", read_only=True)

    class Meta:
        model = PurchaseReceiptItem
        fields = ("id", "purchase_order_item_id", "product_sku", "product_name",
                  "quantity", "unit_cost", "note")
        read_only_fields = fields


class PurchaseReceiptSerializer(serializers.ModelSerializer):
    items = PurchaseReceiptItemSerializer(many=True, read_only=True)
    account_code = serializers.CharField(source="account.code", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)
    cost_center_name = serializers.CharField(source="cost_center.name", read_only=True, allow_null=True)

    class Meta:
        model = PurchaseReceipt
        fields = ("id", "reference", "order", "account", "account_code", "account_name",
                  "cost_center", "cost_center_name", "payable", "total", "received_by",
                  "received_at", "items")
        read_only_fields = fields


class PurchaseOrderSerializer(serializers.ModelSerializer):
    items = PurchaseOrderItemSerializer(many=True, read_only=True)
    receipts = PurchaseReceiptSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = ("id", "reference", "supplier", "store", "status", "total", "due_date",
                  "created_by", "received_by", "created_at", "items", "receipts")
        read_only_fields = fields


class PurchaseOrderCreateSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=64, trim_whitespace=True)
    supplier_id = serializers.IntegerField(min_value=1)
    store_id = serializers.IntegerField(min_value=1)
    due_date = serializers.DateField()
    items = serializers.ListField(child=serializers.DictField(), allow_empty=False)

    def validate_reference(self, value):
        value = value.strip().upper()
        if PurchaseOrder.objects.filter(reference__iexact=value).exists():
            raise serializers.ValidationError("Já existe um pedido com esta referência.")
        return value

    def validate_items(self, items):
        product_ids = [item["product_id"] for item in items if "product_id" in item]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError("Cada produto deve aparecer uma única vez no pedido.")
        return items


class PurchaseOrderItemInputSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))


class PurchaseReceiptLineInputSerializer(serializers.Serializer):
    order_item_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0"))
    note = serializers.CharField(max_length=240, required=False, allow_blank=True, default="")


class PurchaseReceiptInputSerializer(serializers.Serializer):
    idempotency_key = serializers.UUIDField(required=False, default=uuid.uuid4)
    account_id = serializers.IntegerField(min_value=1, required=False)
    cost_center_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    items = PurchaseReceiptLineInputSerializer(many=True, allow_empty=False)
