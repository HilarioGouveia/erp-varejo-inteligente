from django.contrib import admin

from erp_varejo.modules.security.access import accessible_workspaces

from .models import Product, ProductBrand, ProductCategory, ProductSupplier


@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "workspace", "active")
    list_filter = ("active",)
    search_fields = ("name", "workspace__name")

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("workspace", "parent")
        return queryset if request.user.is_superuser else queryset.filter(
            workspace__in=accessible_workspaces(request.user),
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "workspace" and not request.user.is_superuser:
            from erp_varejo.modules.workspaces.models import Workspace
            kwargs["queryset"] = Workspace.objects.filter(
                pk__in=accessible_workspaces(request.user).values("pk"),
            )
        elif db_field.name == "parent" and not request.user.is_superuser:
            kwargs["queryset"] = ProductCategory.objects.filter(
                workspace__in=accessible_workspaces(request.user), parent__isnull=True,
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(ProductBrand)
class ProductBrandAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "active")
    list_filter = ("active",)
    search_fields = ("name", "workspace__name")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if request.user.is_superuser else queryset.filter(
            workspace__in=accessible_workspaces(request.user),
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "workspace" and not request.user.is_superuser:
            from erp_varejo.modules.workspaces.models import Workspace
            kwargs["queryset"] = Workspace.objects.filter(
                pk__in=accessible_workspaces(request.user).values("pk"),
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class ProductSupplierInline(admin.TabularInline):
    model = ProductSupplier
    extra = 0

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "supplier" and not request.user.is_superuser:
            kwargs["queryset"] = kwargs.get("queryset", db_field.remote_field.model.objects).filter(
                workspace__in=accessible_workspaces(request.user),
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "category", "brand", "sale_price", "active")
    search_fields = ("sku", "barcode", "name", "workspace__name", "brand__name", "category__name")
    list_filter = ("active", "category", "brand")
    readonly_fields = ("created_at", "updated_at")
    inlines = (ProductSupplierInline,)
    autocomplete_fields = ("category", "subcategory", "brand")

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("workspace", "category", "brand")
        return queryset if request.user.is_superuser else queryset.filter(
            workspace__in=accessible_workspaces(request.user),
        )

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "workspace") if obj and not request.user.is_superuser else fields

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            workspaces = accessible_workspaces(request.user)
            if db_field.name == "workspace":
                from erp_varejo.modules.workspaces.models import Workspace
                kwargs["queryset"] = Workspace.objects.filter(pk__in=workspaces.values("pk"))
            elif db_field.name in ("category", "subcategory"):
                kwargs["queryset"] = ProductCategory.objects.filter(workspace__in=workspaces)
            elif db_field.name == "brand":
                kwargs["queryset"] = ProductBrand.objects.filter(workspace__in=workspaces)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_delete_permission(self, request, obj=None):
        return False
