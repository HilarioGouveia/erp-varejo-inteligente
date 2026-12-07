from django.contrib import admin

from erp_varejo.modules.catalog.models import Product
from erp_varejo.modules.security.access import accessible_stores, accessible_workspaces, scope_by_store

from .models import (
    FiscalDocument,
    FiscalDocumentLine,
    FiscalDocumentPayment,
    FiscalIssuerProfile,
    FiscalNfceConfig,
    FiscalPaymentMapping,
    FiscalTaxRule,
    ProductFiscalData,
)


@admin.register(FiscalIssuerProfile)
class FiscalIssuerProfileAdmin(admin.ModelAdmin):
    list_display = ("store", "legal_name", "cnpj", "state", "active", "updated_at")
    list_filter = ("active", "state", "tax_regime")
    search_fields = ("store__code", "legal_name", "cnpj")

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user, "store")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "store":
            kwargs["queryset"] = accessible_stores(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(FiscalNfceConfig)
class FiscalNfceConfigAdmin(admin.ModelAdmin):
    list_display = ("issuer", "environment", "series", "next_number", "active")
    list_filter = ("environment", "active")
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user, "issuer__store")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "issuer":
            kwargs["queryset"] = scope_by_store(FiscalIssuerProfile.objects.all(), request.user, "store")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(FiscalPaymentMapping)
class FiscalPaymentMappingAdmin(admin.ModelAdmin):
    list_display = ("issuer", "payment_method", "sefaz_code", "active", "updated_at")
    list_filter = ("active", "payment_method", "issuer__store")
    search_fields = ("issuer__store__code", "sefaz_code")
    readonly_fields = ("updated_at",)

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user, "issuer__store")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "issuer":
            kwargs["queryset"] = scope_by_store(FiscalIssuerProfile.objects.all(), request.user, "store")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(ProductFiscalData)
class ProductFiscalDataAdmin(admin.ModelAdmin):
    list_display = ("product", "ncm", "cest", "origin", "commercial_unit", "active")
    list_filter = ("active", "origin")
    search_fields = ("product__sku", "product__name", "ncm", "cest")

    def get_queryset(self, request):
        workspace_ids = accessible_workspaces(request.user).values_list("pk", flat=True)
        return super().get_queryset(request).filter(product__workspace_id__in=workspace_ids)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "product":
            workspace_ids = accessible_workspaces(request.user).values_list("pk", flat=True)
            kwargs["queryset"] = Product.objects.filter(workspace_id__in=workspace_ids)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(FiscalTaxRule)
class FiscalTaxRuleAdmin(admin.ModelAdmin):
    list_display = ("issuer", "product", "operation", "cfop", "icms_code", "active")
    list_filter = ("operation", "active", "issuer__store")
    search_fields = ("product__sku", "product__name", "cfop")

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user, "issuer__store")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "issuer":
            kwargs["queryset"] = scope_by_store(FiscalIssuerProfile.objects.all(), request.user, "store")
        elif db_field.name == "product":
            workspace_ids = accessible_workspaces(request.user).values_list("pk", flat=True)
            kwargs["queryset"] = Product.objects.filter(workspace_id__in=workspace_ids)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class FiscalDocumentLineInline(admin.TabularInline):
    model = FiscalDocumentLine
    extra = 0
    can_delete = False
    readonly_fields = tuple(field.name for field in FiscalDocumentLine._meta.fields if field.name != "id")

    def has_add_permission(self, request, obj=None):
        return False


class FiscalDocumentPaymentInline(admin.TabularInline):
    model = FiscalDocumentPayment
    extra = 0
    can_delete = False
    readonly_fields = ("method", "amount", "sefaz_code")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(FiscalDocument)
class FiscalDocumentAdmin(admin.ModelAdmin):
    list_display = ("sale", "store", "environment", "status", "number", "access_key", "prepared_at")
    list_filter = ("environment", "status", "store")
    search_fields = ("sale__reference", "access_key", "protocol")
    readonly_fields = tuple(field.name for field in FiscalDocument._meta.fields if field.name != "id")
    inlines = (FiscalDocumentLineInline, FiscalDocumentPaymentInline)

    def get_queryset(self, request):
        return scope_by_store(super().get_queryset(request), request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
