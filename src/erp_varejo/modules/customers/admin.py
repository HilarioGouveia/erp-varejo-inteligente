from django.contrib import admin
from erp_varejo.modules.security.access import accessible_stores

from .models import Customer, CustomerAddress, CustomerConsent, CustomerPrivacyRequest, LoyaltyEntry, LoyaltyProgram


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "document", "email", "phone", "active", "anonymized_at")
    search_fields = ("name", "document", "email", "workspace__name")
    list_filter = ("active",)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        return queryset.filter(workspace__in=accessible_stores(request.user).values("workspace_id")).distinct()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "workspace" and not request.user.is_superuser:
            from erp_varejo.modules.workspaces.models import Workspace
            kwargs["queryset"] = Workspace.objects.filter(
                pk__in=accessible_stores(request.user).values("workspace_id"),
            ).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj and not request.user.is_superuser:
            return (*fields, "workspace")
        return fields


@admin.register(CustomerAddress)
class CustomerAddressAdmin(admin.ModelAdmin):
    list_display = ("customer", "address_type", "city", "state", "is_default", "updated_at")
    search_fields = ("customer__name", "customer__document", "postal_code", "city")
    list_filter = ("address_type", "state", "is_default")
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("customer", "customer__workspace")
        if request.user.is_superuser:
            return queryset
        return queryset.filter(customer__workspace__in=accessible_stores(request.user).values("workspace_id")).distinct()


@admin.register(CustomerConsent)
class CustomerConsentAdmin(admin.ModelAdmin):
    list_display = ("customer", "purpose", "channel", "decision", "source", "recorded_at", "recorded_by")
    list_filter = ("purpose", "channel", "decision", "source")
    search_fields = ("customer__name", "customer__document", "policy_version", "evidence_reference")
    readonly_fields = tuple(field.name for field in CustomerConsent._meta.fields)

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("customer", "customer__workspace", "recorded_by")
        if request.user.is_superuser:
            return queryset
        return queryset.filter(customer__workspace__in=accessible_stores(request.user).values("workspace_id")).distinct()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm("customers.view_customerconsent")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CustomerPrivacyRequest)
class CustomerPrivacyRequestAdmin(admin.ModelAdmin):
    list_display = ("reference", "customer", "kind", "status", "requested_at", "resolved_at")
    list_filter = ("kind", "status", "channel")
    search_fields = ("reference", "customer__name", "customer__document")
    readonly_fields = (
        "reference", "customer", "kind", "channel", "recorded_by", "requested_at", "approved_by",
        "approved_at", "resolved_by", "resolved_at",
    )

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("customer", "customer__workspace")
        if request.user.is_superuser:
            return queryset
        return queryset.filter(customer__workspace__in=accessible_stores(request.user).values("workspace_id")).distinct()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm("customers.approve_customerprivacyrequest")

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return fields if request.user.is_superuser or request.user.has_perm(
            "customers.approve_customerprivacyrequest",
        ) else (*fields, "status")

    def save_model(self, request, obj, form, change):
        if obj.status == CustomerPrivacyRequest.Status.APPROVED and not obj.approved_at:
            from django.utils import timezone
            obj.approved_by = request.user
            obj.approved_at = timezone.now()
        elif obj.status in (CustomerPrivacyRequest.Status.COMPLETED, CustomerPrivacyRequest.Status.DENIED) and not obj.resolved_at:
            from django.utils import timezone
            obj.resolved_by = request.user
            obj.resolved_at = timezone.now()
        super().save_model(request, obj, form, change)


@admin.register(LoyaltyProgram)
class LoyaltyProgramAdmin(admin.ModelAdmin):
    list_display = ("workspace", "enabled", "points_per_currency", "minimum_sale_amount", "version", "updated_at")
    list_filter = ("enabled",)
    search_fields = ("workspace__name",)
    readonly_fields = ("version", "updated_at", "updated_by")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        return queryset.filter(workspace__in=accessible_stores(request.user).values("workspace_id")).distinct()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "workspace" and not request.user.is_superuser:
            from erp_varejo.modules.workspaces.models import Workspace
            kwargs["queryset"] = Workspace.objects.filter(
                pk__in=accessible_stores(request.user).values("workspace_id"),
            ).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(LoyaltyEntry)
class LoyaltyEntryAdmin(admin.ModelAdmin):
    list_display = ("customer", "workspace", "kind", "points", "source_reference", "program_version", "created_at")
    list_filter = ("kind", "workspace")
    search_fields = ("customer__name", "source_reference", "description", "idempotency_key")
    readonly_fields = tuple(field.name for field in LoyaltyEntry._meta.fields)

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("customer", "workspace", "sale", "sale_return", "recorded_by")
        if request.user.is_superuser:
            return queryset
        return queryset.filter(workspace__in=accessible_stores(request.user).values("workspace_id")).distinct()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or request.user.has_perm("customers.view_loyaltyentry")

    def has_delete_permission(self, request, obj=None):
        return False
