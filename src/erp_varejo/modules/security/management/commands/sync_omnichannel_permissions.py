from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


ROLE_PERMISSIONS = {
    "STORE_MANAGER": (
        "sales.view_salesorder", "sales.add_salesorder", "sales.reserve_salesorder",
        "sales.prepare_salesorder", "sales.fulfill_salesorder", "sales.complete_salesorder",
        "sales.cancel_salesorder", "sales.record_salesorderpayment",
    ),
    "SALES_OPERATOR": (
        "sales.view_salesorder", "sales.complete_salesorder", "sales.record_salesorderpayment",
    ),
    "INVENTORY_OPERATOR": (
        "sales.view_salesorder", "sales.reserve_salesorder", "sales.prepare_salesorder",
        "sales.fulfill_salesorder",
    ),
    "DEMO_QA": (
        "sales.view_salesorder", "sales.add_salesorder", "sales.reserve_salesorder",
        "sales.prepare_salesorder", "sales.fulfill_salesorder", "sales.complete_salesorder",
        "sales.cancel_salesorder", "sales.record_salesorderpayment",
    ),
}


class Command(BaseCommand):
    help = "Grant omnichannel order permissions additively to standard roles."

    def handle(self, *args, **options):
        for role_name, names in ROLE_PERMISSIONS.items():
            group = Group.objects.filter(name=role_name).first()
            if not group:
                self.stdout.write(f"{role_name}: grupo ausente, ignorado")
                continue
            expected = {tuple(value.split(".", 1)) for value in names}
            permissions = list(Permission.objects.filter(
                content_type__app_label__in={app for app, _ in expected},
                codename__in={codename for _, codename in expected},
            ))
            found = {f"{item.content_type.app_label}.{item.codename}" for item in permissions}
            missing = sorted(f"{app}.{codename}" for app, codename in expected
                             if f"{app}.{codename}" not in found)
            if missing:
                raise CommandError(f"Permissões ausentes; execute as migrações primeiro: {', '.join(missing)}")
            group.permissions.add(*permissions)
            self.stdout.write(f"{role_name}: permissões omnichannel sincronizadas")
