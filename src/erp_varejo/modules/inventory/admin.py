from django.contrib import admin
from django.db import models
from erp_varejo.modules.security.access import accessible_stores, accessible_workspaces, manageable_stores, scope_by_store

from .models import (InventoryCount, InventoryCountItem, StockBalance, StockMovement,
                     StockTransfer, StockTransferItem, Store)


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "workspace", "active", "is_demo")
    search_fields = ("code", "name", "workspace__name")
    readonly_fields = ("is_demo",)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return fields if request.user.is_superuser else (*fields, "workspace")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "workspace" and not request.user.is_superuser:
            kwargs["queryset"] = accessible_workspaces(request.user).filter(active=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(pk__in=manageable_stores(request.user))


@admin.register(StockBalance)
class StockBalanceAdmin(admin.ModelAdmin):
    list_display = ("product", "store", "quantity", "updated_at")
    list_filter = ("store",)
    readonly_fields = ("product", "store", "quantity", "updated_at")
    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)
    def has_add_permission(self, request):
        return False
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("product", "store", "kind", "quantity_delta", "reference", "performed_by", "created_at")
    list_filter = ("kind", "store")
    readonly_fields = ("product", "store", "kind", "quantity_delta", "reference", "created_at")
    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)
    def has_add_permission(self, request):
        return False
    def has_delete_permission(self, request, obj=None):
        return False


class StockTransferItemInline(admin.TabularInline):
    model = StockTransferItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "quantity", "received_quantity", "discrepancy_reason")


@admin.register(StockTransfer)
class StockTransferAdmin(admin.ModelAdmin):
    list_display = ("reference", "source_store", "destination_store", "status", "created_at", "dispatched_at", "received_at")
    list_filter = ("status", "source_store", "destination_store")
    search_fields = ("reference", "source_store__name", "destination_store__name")
    readonly_fields = ("reference", "source_store", "destination_store", "status", "notes",
                       "created_by", "dispatched_by", "received_by", "created_at", "dispatched_at", "received_at")
    inlines = (StockTransferItemInline,)

    def get_queryset(self, request):
        stores = accessible_stores(request.user)
        return super().get_queryset(request).filter(
            models.Q(source_store__in=stores) | models.Q(destination_store__in=stores),
        ).distinct()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return bool(request.user.is_superuser or request.user.has_perm("inventory.view_stocktransfer"))

    def has_delete_permission(self, request, obj=None):
        return False


class InventoryCountItemInline(admin.TabularInline):
    model = InventoryCountItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "expected_quantity", "counted_quantity")


@admin.register(InventoryCount)
class InventoryCountAdmin(admin.ModelAdmin):
    list_display = ("reference", "store", "status", "created_by", "created_at", "completed_by", "completed_at")
    list_filter = ("status", "store", "created_at")
    search_fields = ("reference", "store__name")
    readonly_fields = ("reference", "store", "status", "notes", "created_by", "completed_by", "created_at", "completed_at")
    inlines = (InventoryCountItemInline,)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)
