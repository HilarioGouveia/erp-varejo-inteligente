from django.contrib import admin, messages
from django.db.models import Q
from django.utils import timezone
from erp_varejo.modules.security.access import scope_by_store

from .models import (CashRegister, CashSession, Sale, SaleItem, SalePayment, SaleRefund, SaleReturn,
                     SaleReturnItem, SalesOrder, SalesOrderEvent, SalesOrderItem)


@admin.register(CashSession)
class CashSessionAdmin(admin.ModelAdmin):
    list_display = ("store", "cash_register", "status", "opened_by", "opened_at", "opening_amount", "expected_cash", "counted_cash", "variance", "closed_at")
    list_filter = ("status", "store", "opened_at")
    readonly_fields = ("store", "opened_by", "opened_at", "opening_amount", "status", "closed_by", "closed_at",
                       "expected_cash", "counted_cash", "variance", "closing_notes")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)


@admin.register(CashRegister)
class CashRegisterAdmin(admin.ModelAdmin):
    list_display = ("store", "code", "name", "active", "created_at")
    list_filter = ("active", "store")
    search_fields = ("code", "name", "store__name")

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0
    readonly_fields = ("product", "quantity", "unit_price", "unit_cost_snapshot", "cost_total", "discount")

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class SaleReturnItemInline(admin.TabularInline):
    model = SaleReturnItem
    extra = 0
    readonly_fields = ("sale_item", "quantity", "amount")

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("reference", "channel", "external_reference", "store", "customer", "total", "status", "created_by", "created_at")
    search_fields = ("reference", "external_reference")
    list_filter = ("status", "channel", "store")
    readonly_fields = ("reference", "channel", "external_reference", "store", "customer", "created_by", "status", "total", "created_at",
                       "cancellation_reason", "canceled_at", "canceled_by")
    inlines = (SaleItemInline,)

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SalePayment)
class SalePaymentAdmin(admin.ModelAdmin):
    list_display = ("sale", "method", "amount", "due_date", "created_at")
    list_filter = ("method", "due_date")
    readonly_fields = ("sale", "method", "amount", "due_date", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SaleRefund)
class SaleRefundAdmin(admin.ModelAdmin):
    list_display = ("payment", "sale_return", "cash_session", "amount", "status", "reason", "requested_by", "processed_by", "created_at")
    list_filter = ("status", "created_at")
    readonly_fields = ("payment", "sale_return", "cash_session", "amount", "reason", "status", "requested_by",
                       "processed_by", "created_at", "processed_at")
    actions = ("confirm_refund_completed",)

    @admin.action(description="Confirmar reembolso já realizado")
    def confirm_refund_completed(self, request, queryset):
        pending = queryset.filter(status=SaleRefund.Status.PENDING)
        gateway_refunds = pending.filter(Q(payment__gateway_provider="MERCADO_PAGO") | Q(gateway_attempt__isnull=False))
        if gateway_refunds.exists():
            self.message_user(request, "Reembolsos Mercado Pago devem ser enviados pela API de processamento.",
                              level=messages.ERROR)
        manual_refunds = pending.exclude(
            Q(payment__gateway_provider="MERCADO_PAGO") | Q(gateway_attempt__isnull=False)
        )
        for refund in manual_refunds:
            refund.status = SaleRefund.Status.REFUNDED
            refund.processed_by = request.user
            refund.processed_at = timezone.now()
            refund.save(update_fields=("status", "processed_by", "processed_at"))
            from erp_varejo.modules.finance.ledger import record_sale_refund
            record_sale_refund(refund, request.user.pk)

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user, "payment__sale__store")

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm("sales.confirm_salerefund")

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm("sales.confirm_salerefund")


@admin.register(SaleReturn)
class SaleReturnAdmin(admin.ModelAdmin):
    list_display = ("reference", "sale", "total_amount", "credited_amount", "refund_amount", "created_by", "created_at")
    search_fields = ("reference", "sale__reference")
    readonly_fields = ("sale", "reference", "reason", "total_amount", "credited_amount",
                       "refund_amount", "created_by", "created_at")
    inlines = (SaleReturnItemInline,)
    def has_add_permission(self, request):
        return False
    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user, "sale__store")
    def has_delete_permission(self, request, obj=None):
        return False


class SalesOrderItemInline(admin.TabularInline):
    model = SalesOrderItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "quantity", "unit_price", "discount")


class SalesOrderEventInline(admin.TabularInline):
    model = SalesOrderEvent
    extra = 0
    can_delete = False
    readonly_fields = ("kind", "status", "payment_status", "note", "actor", "created_at")


@admin.register(SalesOrder)
class SalesOrderAdmin(admin.ModelAdmin):
    list_display = ("external_reference", "channel", "store", "fulfillment", "status",
                    "payment_status", "total", "created_at")
    list_filter = ("channel", "fulfillment", "status", "payment_status", "store")
    search_fields = ("external_reference", "customer__name", "store__name")
    readonly_fields = tuple(field.name for field in SalesOrder._meta.fields)
    inlines = (SalesOrderItemInline, SalesOrderEventInline)

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.has_perm("sales.view_salesorder")

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)
