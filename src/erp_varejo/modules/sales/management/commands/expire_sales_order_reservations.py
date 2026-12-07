from django.core.management.base import BaseCommand

from erp_varejo.modules.sales.adapters import DjangoSalesOrderAdapter
from erp_varejo.modules.sales.order_application import expire_reservations


class Command(BaseCommand):
    help = "Expire reserved omnichannel orders and release their stock reservations."

    def handle(self, *args, **options):
        count = expire_reservations(port=DjangoSalesOrderAdapter())
        self.stdout.write(self.style.SUCCESS(f"Reservas expiradas: {count}"))
