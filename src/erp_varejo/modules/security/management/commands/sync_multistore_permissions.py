from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


ROLE_PERMISSIONS = {
    "RETAIL_ADMIN": (
        "inventory.add_store", "inventory.change_store", "inventory.view_stocktransfer",
        "inventory.add_stocktransfer", "inventory.dispatch_stocktransfer",
        "inventory.receive_stocktransfer", "inventory.cancel_stocktransfer",
        "security.manage_userworkspaceaccess",
    ),
    "STORE_MANAGER": (
        "inventory.add_store", "inventory.change_store", "inventory.view_stocktransfer",
        "inventory.add_stocktransfer", "inventory.dispatch_stocktransfer",
        "inventory.receive_stocktransfer", "inventory.cancel_stocktransfer",
    ),
    "INVENTORY_OPERATOR": (
        "inventory.view_stocktransfer", "inventory.add_stocktransfer",
        "inventory.dispatch_stocktransfer", "inventory.receive_stocktransfer",
        "inventory.cancel_stocktransfer",
    ),
    "DEMO_QA": (
        "inventory.view_stocktransfer", "inventory.add_stocktransfer",
        "inventory.dispatch_stocktransfer", "inventory.receive_stocktransfer",
        "inventory.cancel_stocktransfer",
    ),
}


class Command(BaseCommand):
    help = "Grant multi-store administration and transfer permissions additively."

    def handle(self, *args, **options):
        for role_name, codenames in ROLE_PERMISSIONS.items():
            group = Group.objects.filter(name=role_name).first()
            if not group:
                self.stdout.write(f"{role_name}: grupo ausente, ignorado")
                continue
            expected = {tuple(name.split(".", 1)) for name in codenames}
            permissions = list(Permission.objects.filter(
                content_type__app_label__in={app for app, _ in expected},
                codename__in={codename for _, codename in expected},
            ))
            found = {f"{permission.content_type.app_label}.{permission.codename}" for permission in permissions}
            missing = sorted(f"{app}.{codename}" for app, codename in expected
                             if f"{app}.{codename}" not in found)
            if missing:
                raise CommandError(f"Permissões ausentes; execute as migrações primeiro: {', '.join(missing)}")
            group.permissions.add(*permissions)
            self.stdout.write(f"{role_name}: permissões multi-loja sincronizadas")
