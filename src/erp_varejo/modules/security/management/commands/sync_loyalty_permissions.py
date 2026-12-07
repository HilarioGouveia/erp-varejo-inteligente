from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Adiciona permissões do programa de fidelidade ao grupo RETAIL_ADMIN sem remover permissões existentes."

    def handle(self, *args, **options):
        group = Group.objects.filter(name="RETAIL_ADMIN").first()
        if not group:
            raise CommandError("O grupo RETAIL_ADMIN não existe. Execute seed_rbac primeiro.")
        permission_names = (
            "view_loyaltyprogram", "add_loyaltyprogram", "change_loyaltyprogram", "view_loyaltyentry",
        )
        permissions = list(Permission.objects.filter(
            content_type__app_label="customers", codename__in=permission_names,
        ))
        found = {permission.codename for permission in permissions}
        missing = set(permission_names) - found
        if missing:
            raise CommandError(
                "Permissões de fidelidade não encontradas. Execute migrate antes da sincronização: "
                + ", ".join(sorted(missing))
            )
        group.permissions.add(*permissions)
        self.stdout.write(self.style.SUCCESS(
            "Permissões de configuração e consulta de fidelidade adicionadas ao RETAIL_ADMIN; "
            "as demais permissões foram preservadas."
        ))
