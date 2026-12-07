from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from erp_varejo.modules.suppliers.models import Supplier
from erp_varejo.modules.workspaces.models import Workspace


class ProductCategory(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="product_categories")
    name = models.CharField(max_length=100)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="subcategories")
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("workspace", "name"), condition=Q(parent__isnull=True),
                                    name="uniq_root_category_name_workspace"),
            models.UniqueConstraint(fields=("workspace", "parent", "name"), condition=Q(parent__isnull=False),
                                    name="uniq_subcategory_name_parent_workspace"),
        ]

    def clean(self):
        if self.parent_id and self.parent.workspace_id != self.workspace_id:
            raise ValidationError({"parent": "A categoria pai deve pertencer ao mesmo workspace."})
        if self.parent_id and self.parent.parent_id:
            raise ValidationError({"parent": "A hierarquia permite categoria e subcategoria, sem terceiro nível."})

    def __str__(self):
        return f"{self.parent.name} / {self.name}" if self.parent_id else self.name


class ProductBrand(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="product_brands")
    name = models.CharField(max_length=100)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=("workspace", "name"), name="uniq_brand_name_workspace")]

    def __str__(self):
        return self.name


class Product(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="products")
    sku = models.CharField(max_length=64)
    barcode = models.CharField(max_length=64, blank=True, db_index=True)
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    category = models.ForeignKey(ProductCategory, null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="products")
    subcategory = models.ForeignKey(ProductCategory, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="subcategorized_products")
    brand = models.ForeignKey(ProductBrand, null=True, blank=True, on_delete=models.PROTECT,
                              related_name="products")
    variant_group = models.CharField(max_length=100, blank=True, db_index=True)
    variant_label = models.CharField(max_length=100, blank=True)
    variant_attributes = models.JSONField(default=dict, blank=True)
    suppliers = models.ManyToManyField(Supplier, through="ProductSupplier", related_name="products", blank=True)
    unit = models.CharField(max_length=12, default="UN")
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    sale_price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    minimum_stock = models.DecimalField(max_digits=12, decimal_places=3, default=0,
                                        validators=[MinValueValidator(0)])
    maximum_stock = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True,
                                        validators=[MinValueValidator(0)])
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=("workspace", "sku"), name="uniq_product_sku_workspace"),
            models.UniqueConstraint(fields=("workspace", "barcode"), condition=~Q(barcode=""),
                                    name="uniq_product_barcode_workspace"),
            models.CheckConstraint(
                condition=Q(maximum_stock__isnull=True) | Q(maximum_stock__gte=F("minimum_stock")),
                name="product_max_stock_gte_min_stock",
            ),
        ]

    def save(self, *args, **kwargs):
        self.sku = (self.sku or "").strip().upper()
        self.barcode = (self.barcode or "").strip().upper()
        self.unit = (self.unit or "UN").strip().upper()
        self.variant_group = (self.variant_group or "").strip()
        self.variant_label = (self.variant_label or "").strip()
        super().save(*args, **kwargs)

    def clean(self):
        for field in ("category", "subcategory", "brand"):
            related = getattr(self, field, None)
            if related and related.workspace_id != self.workspace_id:
                raise ValidationError({field: "O cadastro relacionado deve pertencer ao mesmo workspace."})
        if self.subcategory_id and self.subcategory.parent_id != self.category_id:
            raise ValidationError({"subcategory": "A subcategoria deve pertencer à categoria selecionada."})
        if not isinstance(self.variant_attributes, dict):
            raise ValidationError({"variant_attributes": "Informe os atributos da variante como objeto JSON."})
        if self.maximum_stock is not None and self.maximum_stock < self.minimum_stock:
            raise ValidationError({"maximum_stock": "O estoque máximo deve ser maior ou igual ao mínimo."})

    @property
    def margin_amount(self):
        return self.sale_price - self.cost_price

    @property
    def margin_percent(self):
        if not self.sale_price:
            return None
        return (self.margin_amount / self.sale_price * Decimal("100")).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.sku} — {self.name}"


class ProductSupplier(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="supplier_links")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="product_links")
    supplier_sku = models.CharField(max_length=64, blank=True)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                     validators=[MinValueValidator(0)])
    lead_time_days = models.PositiveSmallIntegerField(null=True, blank=True)
    is_preferred = models.BooleanField(default=False)

    class Meta:
        ordering = ("-is_preferred", "supplier__name")
        constraints = [
            models.UniqueConstraint(fields=("product", "supplier"), name="uniq_product_supplier"),
            models.UniqueConstraint(fields=("product",), condition=Q(is_preferred=True),
                                    name="uniq_preferred_supplier_product"),
        ]

    def clean(self):
        if self.product_id and self.supplier_id and self.product.workspace_id != self.supplier.workspace_id:
            raise ValidationError({"supplier": "O fornecedor deve pertencer ao mesmo workspace do produto."})

    def __str__(self):
        return f"{self.product.sku} — {self.supplier.name}"
