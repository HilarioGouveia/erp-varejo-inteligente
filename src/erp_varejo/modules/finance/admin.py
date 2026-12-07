from django.contrib import admin
from erp_varejo.modules.security.access import accessible_stores, scope_by_store

from .models import ChartOfAccount, CostCenter, FinancialTransaction, Payable, Receivable, ReceivableCredit


@admin.register(ChartOfAccount)
class ChartOfAccountAdmin(admin.ModelAdmin):
    list_display = ("workspace", "code", "name", "group", "parent", "active", "system_key")
    list_filter = ("workspace", "group", "active")
    search_fields = ("code", "name")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            workspace_id__in=accessible_stores(request.user).values("workspace_id"),
        )


@admin.register(CostCenter)
class CostCenterAdmin(admin.ModelAdmin):
    list_display = ("workspace", "code", "name", "store", "parent", "is_default", "active")
    list_filter = ("workspace", "store", "active", "is_default")
    search_fields = ("code", "name")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            workspace_id__in=accessible_stores(request.user).values("workspace_id"),
        )


@admin.register(FinancialTransaction)
class FinancialTransactionAdmin(admin.ModelAdmin):
    list_display = ("occurred_at", "competence_date", "store", "direction", "category", "account", "cost_center", "amount", "payment_method", "reference")
    list_filter = ("direction", "category", "payment_method", "occurred_at", "store")
    search_fields = ("reference", "description", "source_type", "source_id")
    readonly_fields = tuple(field.name for field in FinancialTransaction._meta.fields)

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Receivable)
class ReceivableAdmin(admin.ModelAdmin):
    list_display = ("reference", "customer", "amount", "settled_amount", "settlement_method", "due_date", "status")
    search_fields = ("reference", "customer__name")
    list_filter = ("status", "due_date")
    readonly_fields = ("customer", "reference", "amount", "due_date", "status",
                       "paid_at", "paid_by", "settled_amount", "settlement_method",
                       "settlement_reference", "created_at")

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payable)
class PayableAdmin(admin.ModelAdmin):
    list_display = ("reference", "supplier", "amount", "settled_amount", "settlement_method", "due_date", "status")
    search_fields = ("reference", "supplier__name")
    list_filter = ("status", "due_date")
    readonly_fields = ("supplier", "reference", "amount", "due_date", "status",
                       "paid_at", "paid_by", "settled_amount", "settlement_method",
                       "settlement_reference", "created_at")

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ReceivableCredit)
class ReceivableCreditAdmin(admin.ModelAdmin):
    list_display = ("reference", "receivable", "amount", "reason", "created_by", "created_at")
    readonly_fields = ("receivable", "reference", "amount", "reason", "created_by", "created_at")
    def has_add_permission(self, request):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
