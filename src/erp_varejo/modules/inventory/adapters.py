from decimal import Decimal

from django.apps import apps
from django.db import transaction
from django.db.models import Sum
from django.db.models import Q
from django.utils import timezone

from erp_varejo.modules.catalog.models import Product

from .models import StockBalance, StockMovement, Store


def active_reservation_quantity(product_id, store_id):
    reservation_model = apps.get_model("sales", "StockReservation")
    return reservation_model.objects.filter(
        product_id=product_id, store_id=store_id,
        status="ACTIVE",
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")


class DjangoInventoryAdapter:
    def transaction(self):
        return transaction.atomic()

    def active_product_and_store(self, product_id, store_id):
        store = Store.objects.filter(pk=store_id, active=True).select_related("workspace").first()
        return bool(store and Product.objects.filter(
            pk=product_id, active=True, workspace_id=store.workspace_id,
        ).exists())

    def lock_stock_quantity(self, product_id, store_id):
        # Locking the store also serializes first-time balance creation for that store.
        Store.objects.select_for_update().get(pk=store_id)
        balance, _ = StockBalance.objects.select_for_update().get_or_create(
            product_id=product_id, store_id=store_id, defaults={"quantity": Decimal("0")})
        return balance.quantity - active_reservation_quantity(product_id, store_id)

    def record_adjustment(self, product_id, store_id, quantity_delta,
                          new_quantity, reason, actor_id):
        balance = StockBalance.objects.select_for_update().get(
            product_id=product_id, store_id=store_id)
        reserved = active_reservation_quantity(product_id, store_id)
        balance.quantity = new_quantity + reserved
        balance.save(update_fields=("quantity", "updated_at"))
        movement = StockMovement.objects.create(
            product_id=product_id, store_id=store_id,
            kind=StockMovement.Kind.ADJUSTMENT, quantity_delta=quantity_delta,
            reference=f"ADJ-{balance.pk}-{balance.updated_at:%Y%m%d%H%M%S%f}",
            reason=reason, performed_by_id=actor_id,
        )
        return movement.pk
