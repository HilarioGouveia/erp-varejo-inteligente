from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from erp_varejo.modules.security.access import manageable_stores

from .models import UserStoreAccess, UserWorkspaceAccess

User = get_user_model()


admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class RestrictedUserAdmin(UserAdmin):
    list_display = ("username", "email", "is_active", "is_staff")
    list_filter = ("is_active", "groups")

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.has_perm("auth.view_user")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if request.user.is_superuser else queryset.filter(is_superuser=False)

    def get_fieldsets(self, request, obj=None):
        if request.user.is_superuser:
            return super().get_fieldsets(request, obj)
        if obj is None:
            return (
                (None, {"classes": ("wide",), "fields": ("username", "password1", "password2")} ),
                ("Informações pessoais", {"fields": ("first_name", "last_name", "email")} ),
                ("Acesso", {"fields": ("is_active", "groups")} ),
            )
        return (
            (None, {"fields": ("username",)}),
            ("Informações pessoais", {"fields": ("first_name", "last_name", "email")} ),
            ("Acesso", {"fields": ("is_active", "groups")} ),
            ("Datas", {"fields": ("last_login", "date_joined")} ),
        )

    def get_readonly_fields(self, request, obj=None):
        if request.user.is_superuser:
            return super().get_readonly_fields(request, obj)
        return ("last_login", "date_joined")

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "groups" and not request.user.is_superuser:
            kwargs["queryset"] = Group.objects.filter(
                name__in=("RETAIL_ADMIN", "STORE_MANAGER", "SALES_OPERATOR", "INVENTORY_OPERATOR",
                          "PURCHASING", "FINANCE", "AUDITOR", "FISCAL_ADMIN")
            )
        if db_field.name == "user_permissions" and not request.user.is_superuser:
            kwargs["queryset"] = db_field.remote_field.model.objects.none()
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            obj.is_staff = False
            obj.is_superuser = False
        super().save_model(request, obj, form, change)


@admin.register(Group)
class RoleGroupAdmin(admin.ModelAdmin):
    list_display = ("name",)

    def has_module_permission(self, request):
        return request.user.is_superuser


@admin.register(UserStoreAccess)
class UserStoreAccessAdmin(admin.ModelAdmin):
    list_display = ("user", "store", "active", "granted_by", "created_at")
    list_filter = ("active", "store")
    search_fields = ("user__username", "user__email", "store__name", "store__code")
    readonly_fields = ("created_at",)

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.has_perm("security.manage_userstoreaccess")

    def save_model(self, request, obj, form, change):
        if not obj.granted_by_id:
            obj.granted_by = request.user
        super().save_model(request, obj, form, change)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            if db_field.name == "store":
                kwargs["queryset"] = manageable_stores(request.user)
            elif db_field.name == "granted_by":
                kwargs["queryset"] = User.objects.filter(pk=request.user.pk)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)


@admin.register(UserWorkspaceAccess)
class UserWorkspaceAccessAdmin(admin.ModelAdmin):
    list_display = ("user", "workspace", "active", "granted_by", "created_at")
    list_filter = ("active", "workspace")
    search_fields = ("user__username", "user__email", "workspace__name", "workspace__code")
    readonly_fields = ("created_at",)

    def has_module_permission(self, request):
        return request.user.is_superuser or request.user.has_perm("security.manage_userworkspaceaccess")

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            if db_field.name == "granted_by":
                kwargs["queryset"] = User.objects.filter(pk=request.user.pk)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
