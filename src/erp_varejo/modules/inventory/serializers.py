from decimal import Decimal
from rest_framework import serializers

from erp_varejo.modules.workspaces.models import Workspace
from erp_varejo.modules.security.access import accessible_stores, accessible_workspaces

from .models import (InventoryCount, InventoryCountItem, StockBalance, StockMovement,
                     StockTransfer, StockTransferItem, Store)


class StoreSerializer(serializers.ModelSerializer):
    workspace = serializers.PrimaryKeyRelatedField(queryset=Workspace.objects.all())
    workspace_name = serializers.CharField(source="workspace.name", read_only=True)

    class Meta:
        model = Store
        fields = "__all__"
        read_only_fields = ("is_demo",)

    def validate_code(self, value):
        value = value.strip().upper()
        workspace = self.initial_data.get("workspace") or getattr(self.instance, "workspace_id", None)
        existing = Store.objects.filter(workspace_id=workspace, code__iexact=value)
        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise serializers.ValidationError("Já existe uma loja com este código neste workspace.")
        return value

    def validate_state(self, value):
        value = value.strip().upper()
        if value and (len(value) != 2 or not value.isalpha()):
            raise serializers.ValidationError("Informe a UF com duas letras.")
        return value

    def validate_postal_code(self, value):
        value = value.strip()
        digits = "".join(character for character in value if character.isdigit())
        if value and len(digits) != 8:
            raise serializers.ValidationError("Informe um CEP com oito dígitos.")
        return f"{digits[:5]}-{digits[5:]}" if digits else ""

    def validate_timezone(self, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise serializers.ValidationError("Informe um identificador de fuso horário válido.")
        return value

    def validate_workspace(self, workspace):
        if not workspace.active:
            raise serializers.ValidationError("O workspace está inativo.")
        request = self.context.get("request")
        if not request:
            return workspace
        if request.user.is_superuser:
            return workspace
        if not accessible_workspaces(request.user).filter(pk=workspace.pk).exists():
            raise serializers.ValidationError("Você não pode criar lojas neste workspace.")
        if self.instance and self.instance.workspace_id != workspace.pk:
            raise serializers.ValidationError("O workspace da loja não pode ser alterado.")
        return workspace


class StockTransferItemInputSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal("0.001"))


class StockTransferCreateSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=64, trim_whitespace=True)
    source_store_id = serializers.IntegerField(min_value=1)
    destination_store_id = serializers.IntegerField(min_value=1)
    notes = serializers.CharField(max_length=240, required=False, allow_blank=True)
    items = StockTransferItemInputSerializer(many=True, allow_empty=False)

    def validate_reference(self, value):
        value = value.strip()
        if StockTransfer.objects.filter(reference=value).exists():
            raise serializers.ValidationError("Já existe uma transferência com esta referência.")
        return value

    def validate(self, attrs):
        if attrs["source_store_id"] == attrs["destination_store_id"]:
            raise serializers.ValidationError("A loja de origem e destino devem ser diferentes.")
        product_ids = [item["product_id"] for item in attrs["items"]]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError({"items": "Cada produto deve aparecer uma única vez."})
        return attrs


class StockTransferItemSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = StockTransferItem
        fields = ("id", "product", "product_sku", "product_name", "quantity",
                  "received_quantity", "discrepancy_reason")


class StockTransferReceiveItemSerializer(serializers.Serializer):
    item_id = serializers.IntegerField(min_value=1)
    received_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal("0"))
    discrepancy_reason = serializers.CharField(max_length=240, required=False, allow_blank=True, trim_whitespace=True)


class StockTransferReceiveSerializer(serializers.Serializer):
    items = StockTransferReceiveItemSerializer(many=True, allow_empty=False)

    def validate_items(self, items):
        if len({item["item_id"] for item in items}) != len(items):
            raise serializers.ValidationError("Cada item da transferência deve aparecer uma única vez.")
        for item in items:
            if item.get("discrepancy_reason") and not item["discrepancy_reason"].strip():
                raise serializers.ValidationError("A justificativa da divergência não pode ficar vazia.")
        return items


class StockTransferSerializer(serializers.ModelSerializer):
    source_store_name = serializers.CharField(source="source_store.name", read_only=True)
    destination_store_name = serializers.CharField(source="destination_store.name", read_only=True)
    items = StockTransferItemSerializer(many=True, read_only=True)

    class Meta:
        model = StockTransfer
        fields = ("id", "reference", "source_store", "source_store_name", "destination_store",
                  "destination_store_name", "status", "notes", "items", "created_by",
                  "dispatched_by", "received_by", "created_at", "dispatched_at", "received_at")
        read_only_fields = fields

class StockBalanceSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    store_code = serializers.CharField(source="store.code", read_only=True)
    reserved_quantity = serializers.DecimalField(source="_reserved_quantity", max_digits=14,
                                                 decimal_places=3, read_only=True)
    available_quantity = serializers.DecimalField(source="_available_quantity", max_digits=14,
                                                  decimal_places=3, read_only=True)

    class Meta:
        model = StockBalance
        fields = ("id", "product", "product_sku", "store", "store_code", "quantity",
                  "reserved_quantity", "available_quantity", "updated_at")


class StockMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockMovement
        fields = ("id", "product", "store", "kind", "quantity_delta", "reference",
                  "reason", "performed_by", "created_at")
        read_only_fields = fields


class InventoryCountItemInputSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    counted_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal("0"))


class InventoryCountCreateSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=64, trim_whitespace=True)
    store_id = serializers.IntegerField(min_value=1)
    notes = serializers.CharField(max_length=240, required=False, allow_blank=True)
    items = InventoryCountItemInputSerializer(many=True, allow_empty=False)

    def validate_reference(self, value):
        value = value.strip()
        if InventoryCount.objects.filter(reference=value).exists():
            raise serializers.ValidationError("Já existe um inventário com esta referência.")
        return value

    def validate_items(self, items):
        product_ids = [item["product_id"] for item in items]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError("Cada produto deve aparecer uma única vez no inventário.")
        return items


class InventoryCountItemSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    variance = serializers.SerializerMethodField()

    class Meta:
        model = InventoryCountItem
        fields = ("id", "product", "product_sku", "product_name", "expected_quantity",
                  "counted_quantity", "variance")

    def get_variance(self, obj):
        return obj.counted_quantity - obj.expected_quantity


class InventoryCountSerializer(serializers.ModelSerializer):
    store_name = serializers.CharField(source="store.name", read_only=True)
    items = InventoryCountItemSerializer(many=True, read_only=True)

    class Meta:
        model = InventoryCount
        fields = ("id", "reference", "store", "store_name", "status", "notes",
                  "created_by", "completed_by", "created_at", "completed_at", "items")
        read_only_fields = fields


class InventoryAdjustmentSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    store_id = serializers.IntegerField(min_value=1)
    quantity_delta = serializers.DecimalField(max_digits=14, decimal_places=3)
    reason = serializers.CharField(max_length=240, trim_whitespace=True)
