from django.db import models
from erp_varejo.modules.inventory.models import Store
from erp_varejo.modules.workspaces.models import Workspace
from rest_framework.exceptions import PermissionDenied


def accessible_stores(user):
    stores = Store.objects.all()
    if user.is_superuser:
        return stores
    return stores.filter(user_accesses__user=user, user_accesses__active=True).distinct()


def manageable_stores(user):
    """Stores directly assigned to the user or covered by explicit workspace administration access."""
    stores = Store.objects.all()
    if user.is_superuser:
        return stores
    return stores.filter(
        models.Q(user_accesses__user=user, user_accesses__active=True)
        | models.Q(workspace__user_accesses__user=user, workspace__user_accesses__active=True)
    ).distinct()


def accessible_workspaces(user):
    workspaces = Workspace.objects.all()
    if user.is_superuser:
        return workspaces
    return workspaces.filter(
        models.Q(user_accesses__user=user, user_accesses__active=True)
        | models.Q(stores__user_accesses__user=user, stores__user_accesses__active=True)
    ).distinct()


def get_store_context(user, selected_store_id=None):
    if selected_store_id in (None, ""):
        return None
    try:
        selected_store_id = int(selected_store_id)
    except (TypeError, ValueError) as exc:
        raise PermissionDenied("O workspace de loja selecionado é inválido.") from exc
    store = accessible_stores(user).filter(pk=selected_store_id).first()
    if not store:
        raise PermissionDenied("Você não tem acesso à loja selecionada.")
    return store


def scope_by_store(queryset, user, field="store", selected_store_id=None):
    store = get_store_context(user, selected_store_id)
    if store:
        return queryset.filter(**{f"{field}__id": store.pk})
    if user.is_superuser:
        return queryset
    return queryset.filter(**{
        f"{field}__user_accesses__user": user,
        f"{field}__user_accesses__active": True,
    }).distinct()
