from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


CRM_PERMISSION_NAMES = ("add_customer", "change_customer")


class Command(BaseCommand):
    help = "Adiciona ao DEMO_QA permissões básicas de cadastro CRM sem substituir outras permissões do grupo."

    def handle(self, *args, **options):
        group = Group.objects.filter(name="DEMO_QA").first()
        if not group:
            raise CommandError("Grupo DEMO_QA ausente. Execute seed_rbac antes desta sincronização.")
        permissions = list(Permission.objects.filter(
            content_type__app_label="customers", codename__in=CRM_PERMISSION_NAMES,
        ))
        found = {permission.codename for permission in permissions}
        missing = set(CRM_PERMISSION_NAMES) - found
        if missing:
            raise CommandError(f"Permissões CRM ausentes após migrate: {', '.join(sorted(missing))}")
        group.permissions.add(*permissions)
        self.stdout.write(self.style.SUCCESS(
            "DEMO_QA recebeu add_customer e change_customer; permissões existentes foram preservadas."
        ))
