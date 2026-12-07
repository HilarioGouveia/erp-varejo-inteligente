from django.contrib import admin
from erp_varejo.modules.security.access import scope_by_store

from .models import PurchaseOrder, PurchaseOrderItem


class PurchaseItemInline(admin.TabularInline):
    model = PurchaseOrderItem
    extra = 0


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ("reference", "supplier", "store", "status", "total", "created_by", "received_by")
    search_fields = ("reference", "supplier__name")
    list_filter = ("status", "store")
    inlines = (PurchaseItemInline,)
    readonly_fields = ("reference", "supplier", "store", "status", "total", "due_date",
                       "created_by", "received_by", "created_at")

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
