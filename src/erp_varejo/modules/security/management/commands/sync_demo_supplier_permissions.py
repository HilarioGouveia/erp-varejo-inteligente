from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Adiciona permissões de cadastro de fornecedores ao DEMO_QA sem remover permissões existentes."

    def handle(self, *args, **options):
        group = Group.objects.filter(name="DEMO_QA").first()
        if not group:
            raise CommandError("Grupo DEMO_QA ausente. Execute seed_rbac antes desta sincronização.")

        expected = {"add_supplier", "change_supplier"}
        permissions = list(Permission.objects.filter(
            content_type__app_label="suppliers", codename__in=expected,
        ))
        found = {permission.codename for permission in permissions}
        missing = expected - found
        if missing:
            raise CommandError(
                "Permissões ausentes; execute as migrações primeiro: " + ", ".join(sorted(missing))
            )

        group.permissions.add(*permissions)
        self.stdout.write(
            self.style.SUCCESS("DEMO_QA recebeu permissões para criar e editar fornecedores.")
        )
