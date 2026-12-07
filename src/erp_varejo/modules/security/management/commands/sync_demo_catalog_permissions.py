from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Adiciona permissões de manutenção de produtos a STORE_MANAGER e DEMO_QA sem remover permissões existentes."

    def handle(self, *args, **options):
        permissions = list(Permission.objects.filter(
            content_type__app_label="catalog",
            codename__in=("add_product", "change_product"),
        ))
        if len(permissions) != 2:
            raise CommandError("Permissões de produto não encontradas. Execute migrate antes da sincronização.")
        missing = []
        for name in ("STORE_MANAGER", "DEMO_QA"):
            group = Group.objects.filter(name=name).first()
            if not group:
                missing.append(name)
                continue
            group.permissions.add(*permissions)
        if missing:
            raise CommandError("Grupos não encontrados: " + ", ".join(missing) + ". Execute seed_rbac primeiro.")
        self.stdout.write(self.style.SUCCESS(
            "Permissões de cadastro/edição de produtos adicionadas a STORE_MANAGER e DEMO_QA; "
            "as demais permissões foram preservadas."
        ))
