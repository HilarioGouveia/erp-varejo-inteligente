from django.db import transaction
from rest_framework import serializers

from erp_varejo.modules.security.access import accessible_workspaces, get_store_context
from erp_varejo.modules.suppliers.models import Supplier

from .models import Product, ProductBrand, ProductCategory


class ProductCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = ("id", "name", "parent", "active")


class ProductBrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductBrand
        fields = ("id", "name", "active")


class ProductSerializer(serializers.ModelSerializer):
    suppliers = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    supplier_ids = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Supplier.objects.all(), required=False, write_only=True,
    )
    margin_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    margin_percent = serializers.DecimalField(max_digits=8, decimal_places=2, read_only=True, allow_null=True)
    variant_attributes = serializers.DictField(required=False, default=dict)

    class Meta:
        model = Product
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at", "workspace")

    def _workspace(self):
        if self.instance:
            return self.instance.workspace
        request = self.context.get("request")
        if not request:
            return None
        store = get_store_context(request.user, request.headers.get("X-ERP-Store-ID"))
        if store:
            return store.workspace
        workspaces = accessible_workspaces(request.user)
        if workspaces.count() == 1:
            return workspaces.first()
        return None

    def validate(self, attrs):
        workspace = self._workspace()
        if workspace is None:
            raise serializers.ValidationError({"detail": "Selecione uma loja para definir o workspace do produto."})

        sku = (attrs.get("sku", getattr(self.instance, "sku", "")) or "").strip().upper()
        barcode = (attrs.get("barcode", getattr(self.instance, "barcode", "")) or "").strip().upper()
        attrs["sku"] = sku
        attrs["barcode"] = barcode
        attrs["unit"] = (attrs.get("unit", getattr(self.instance, "unit", "UN")) or "UN").strip().upper()
        attrs["variant_group"] = (attrs.get("variant_group", getattr(self.instance, "variant_group", "")) or "").strip()
        attrs["variant_label"] = (attrs.get("variant_label", getattr(self.instance, "variant_label", "")) or "").strip()
        duplicate_sku = Product.objects.filter(workspace=workspace, sku=sku)
        duplicate_barcode = Product.objects.filter(workspace=workspace, barcode=barcode) if barcode else None
        if self.instance:
            duplicate_sku = duplicate_sku.exclude(pk=self.instance.pk)
            if duplicate_barcode is not None:
                duplicate_barcode = duplicate_barcode.exclude(pk=self.instance.pk)
        if duplicate_sku.exists():
            raise serializers.ValidationError({"sku": "Já existe um produto com este SKU neste workspace."})
        if duplicate_barcode is not None and duplicate_barcode.exists():
            raise serializers.ValidationError({"barcode": "Este código de barras já está associado a outro produto neste workspace."})

        category = attrs.get("category", getattr(self.instance, "category", None))
        subcategory = attrs.get("subcategory", getattr(self.instance, "subcategory", None))
        brand = attrs.get("brand", getattr(self.instance, "brand", None))
        for field, related in (("category", category), ("subcategory", subcategory),
                               ("brand", brand)):
            if related and related.workspace_id != workspace.pk:
                raise serializers.ValidationError({field: "Selecione um cadastro do mesmo workspace."})
        if category and category.parent_id:
            raise serializers.ValidationError({"category": "Selecione uma categoria de primeiro nível."})
        if subcategory and (not category or subcategory.parent_id != category.pk):
            raise serializers.ValidationError({"subcategory": "A subcategoria não pertence à categoria selecionada."})
        attributes = attrs.get("variant_attributes", getattr(self.instance, "variant_attributes", {}))
        if not isinstance(attributes, dict):
            raise serializers.ValidationError({"variant_attributes": "Informe os atributos como objeto JSON."})
        minimum = attrs.get("minimum_stock", getattr(self.instance, "minimum_stock", 0))
        maximum = attrs.get("maximum_stock", getattr(self.instance, "maximum_stock", None))
        if maximum is not None and maximum < minimum:
            raise serializers.ValidationError({"maximum_stock": "O estoque máximo deve ser maior ou igual ao mínimo."})
        suppliers = attrs.get("supplier_ids")
        if suppliers is not None:
            foreign = [supplier.pk for supplier in suppliers if supplier.workspace_id != workspace.pk]
            if foreign:
                raise serializers.ValidationError({"supplier_ids": "Todos os fornecedores devem pertencer ao mesmo workspace."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        suppliers = validated_data.pop("supplier_ids", None)
        product = super().create(validated_data)
        if suppliers is not None:
            product.suppliers.set(suppliers)
        return product

    @transaction.atomic
    def update(self, instance, validated_data):
        suppliers = validated_data.pop("supplier_ids", None)
        product = super().update(instance, validated_data)
        if suppliers is not None:
            product.suppliers.set(suppliers)
        return product
