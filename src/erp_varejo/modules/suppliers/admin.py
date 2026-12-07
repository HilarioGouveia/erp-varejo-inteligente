from django.contrib import admin
from erp_varejo.modules.security.access import accessible_workspaces

from .models import Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "document", "email", "active")
    search_fields = ("name", "document", "email", "workspace__name")
    list_filter = ("active",)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if request.user.is_superuser else queryset.filter(
            workspace__in=accessible_workspaces(request.user),
        )

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "workspace") if obj and not request.user.is_superuser else fields

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "workspace" and not request.user.is_superuser:
            kwargs["queryset"] = accessible_workspaces(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
