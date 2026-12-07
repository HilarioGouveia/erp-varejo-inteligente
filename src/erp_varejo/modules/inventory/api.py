from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet, ModelViewSet, ReadOnlyModelViewSet
from rest_framework.decorators import action
from django.db import transaction
from django.db.models import Q
from django.apps import apps
from django.db.models import DecimalField, ExpressionWrapper, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date

from .adapters import DjangoInventoryAdapter
from .adapters import active_reservation_quantity
from .application import InventoryRuleViolation, adjust_stock
from .models import (InventoryCount, InventoryCountItem, StockBalance, StockMovement,
                     StockTransfer, StockTransferItem, Store)
from erp_varejo.modules.catalog.models import Product
from .serializers import (InventoryAdjustmentSerializer, StockBalanceSerializer,
                          InventoryCountCreateSerializer, InventoryCountSerializer,
                          StockMovementSerializer, StoreSerializer, StockTransferCreateSerializer,
                          StockTransferReceiveSerializer, StockTransferSerializer)
from erp_varejo.modules.security.access import accessible_stores, manageable_stores, scope_by_store
from erp_varejo.modules.security.models import UserStoreAccess


class StoreViewSet(ModelViewSet):
    queryset = Store.objects.all()
    serializer_class = StoreSerializer

    def get_queryset(self):
        user = self.request.user
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            return manageable_stores(user)
        if (self.request.query_params.get("scope") == "manageable"
                and (user.has_perm("inventory.change_store") or user.has_perm("inventory.add_store"))):
            return manageable_stores(user)
        return accessible_stores(user)

    def perform_create(self, serializer):
        workspace = serializer.validated_data["workspace"]
        store = serializer.save(is_demo=workspace.is_demo)
        UserStoreAccess.objects.get_or_create(
            user=self.request.user, store=store,
            defaults={"active": True, "granted_by": self.request.user},
        )

class StockTransferViewSet(ModelViewSet):
    queryset = StockTransfer.objects.select_related("source_store", "destination_store", "created_by").prefetch_related("items__product")
    serializer_class = StockTransferSerializer
    http_method_names = ("get", "post", "head", "options")
    permission_map = {
        "create": {"POST": "inventory.add_stocktransfer"},
        "dispatch": {"POST": "inventory.dispatch_stocktransfer"},
        "receive": {"POST": "inventory.receive_stocktransfer"},
        "cancel": {"POST": "inventory.cancel_stocktransfer"},
    }

    def get_queryset(self):
        stores = accessible_stores(self.request.user)
        queryset = super().get_queryset().filter(
            Q(source_store__in=stores) | Q(destination_store__in=stores),
        )
        selected = self.request.headers.get("X-ERP-Store-ID")
        if selected:
            queryset = queryset.filter(Q(source_store_id=selected) | Q(destination_store_id=selected))
        return queryset.distinct()

    def get_serializer_class(self):
        if self.action == "create":
            return StockTransferCreateSerializer
        return StockTransferSerializer

    def create(self, request, *args, **kwargs):
        payload = self.get_serializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        selected = request.headers.get("X-ERP-Store-ID")
        if selected and str(data["source_store_id"]) != selected:
            raise ValidationError("A loja ativa deve ser a origem da transferência.")
        stores = accessible_stores(request.user).filter(
            pk__in=(data["source_store_id"], data["destination_store_id"]), active=True,
        ).select_related("workspace")
        stores_by_id = {store.pk: store for store in stores}
        source = stores_by_id.get(data["source_store_id"])
        destination = stores_by_id.get(data["destination_store_id"])
        if not source or not destination:
            raise ValidationError("Você precisa ter acesso às duas lojas ativas.")
        if source.workspace_id != destination.workspace_id:
            raise ValidationError("Transferências só podem ocorrer entre lojas do mesmo workspace.")
        product_ids = [item["product_id"] for item in data["items"]]
        products = set(Product.objects.filter(
            pk__in=product_ids, workspace_id=source.workspace_id, active=True,
        ).values_list("pk", flat=True))
        if products != set(product_ids):
            raise ValidationError({"items": "Todos os produtos devem estar ativos e pertencer ao workspace das lojas."})
        with transaction.atomic():
            transfer = StockTransfer.objects.create(
                reference=data["reference"], source_store=source, destination_store=destination,
                notes=data.get("notes", ""), created_by=request.user,
            )
            StockTransferItem.objects.bulk_create([
                StockTransferItem(transfer=transfer, product_id=item["product_id"], quantity=item["quantity"])
                for item in data["items"]
            ])
        transfer = self.get_queryset().get(pk=transfer.pk)
        return Response(StockTransferSerializer(transfer).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=("post",))
    def dispatch(self, request, pk=None):
        transfer = self.get_object()
        if not accessible_stores(request.user).filter(pk=transfer.source_store_id).exists():
            raise ValidationError("Você não tem acesso à loja de origem.")
        with transaction.atomic():
            transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
            if transfer.status != StockTransfer.Status.DRAFT:
                raise ValidationError("Somente transferências em rascunho podem ser enviadas.")
            Store.objects.select_for_update().get(pk=transfer.source_store_id)
            for item in transfer.items.select_related("product"):
                balance, _ = StockBalance.objects.select_for_update().get_or_create(
                    store_id=transfer.source_store_id, product_id=item.product_id,
                    defaults={"quantity": 0},
                )
                available = balance.quantity - active_reservation_quantity(item.product_id, transfer.source_store_id)
                if available < item.quantity:
                    raise ValidationError(f"Estoque insuficiente para {item.product.sku}.")
                balance.quantity -= item.quantity
                balance.save(update_fields=("quantity", "updated_at"))
                StockMovement.objects.create(
                    product_id=item.product_id, store_id=transfer.source_store_id,
                    kind=StockMovement.Kind.TRANSFER_OUT, quantity_delta=-item.quantity,
                    reference=transfer.reference, reason=f"Transferência para {transfer.destination_store.code}",
                    performed_by=request.user,
                )
            transfer.status = StockTransfer.Status.IN_TRANSIT
            transfer.dispatched_by = request.user
            transfer.dispatched_at = timezone.now()
            transfer.save(update_fields=("status", "dispatched_by", "dispatched_at"))
        return Response(StockTransferSerializer(self.get_queryset().get(pk=transfer.pk)).data)

    @action(detail=True, methods=("post",))
    def receive(self, request, pk=None):
        transfer = self.get_object()
        if not accessible_stores(request.user).filter(pk=transfer.destination_store_id).exists():
            raise ValidationError("Você não tem acesso à loja de destino.")
        with transaction.atomic():
            transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
            if transfer.status != StockTransfer.Status.IN_TRANSIT:
                raise ValidationError("Somente transferências em trânsito podem ser recebidas.")
            Store.objects.select_for_update().get(pk=transfer.destination_store_id)
            transfer_items = list(transfer.items.select_for_update().all())
            if request.data.get("items") is None:
                receipts = {item.pk: {"received_quantity": item.quantity, "discrepancy_reason": ""}
                            for item in transfer_items}
            else:
                payload = StockTransferReceiveSerializer(data=request.data)
                payload.is_valid(raise_exception=True)
                receipts = {row["item_id"]: row for row in payload.validated_data["items"]}
                if set(receipts) != {item.pk for item in transfer_items}:
                    raise ValidationError({"items": "Informe a quantidade recebida de todos os itens da transferência."})
            divergent = False
            for item in transfer_items:
                receipt = receipts[item.pk]
                received_quantity = receipt["received_quantity"]
                if received_quantity > item.quantity:
                    raise ValidationError({"items": f"A quantidade recebida de {item.product.sku} excede a enviada."})
                if received_quantity < item.quantity and not receipt.get("discrepancy_reason", "").strip():
                    raise ValidationError({"items": f"Informe o motivo da divergência de {item.product.sku}."})
                divergent = divergent or received_quantity < item.quantity
                balance, _ = StockBalance.objects.select_for_update().get_or_create(
                    store_id=transfer.destination_store_id, product_id=item.product_id,
                    defaults={"quantity": 0},
                )
                balance.quantity += received_quantity
                balance.save(update_fields=("quantity", "updated_at"))
                item.received_quantity = received_quantity
                item.discrepancy_reason = receipt.get("discrepancy_reason", "").strip()
                item.save(update_fields=("received_quantity", "discrepancy_reason"))
                if received_quantity:
                    StockMovement.objects.create(
                        product_id=item.product_id, store_id=transfer.destination_store_id,
                        kind=StockMovement.Kind.TRANSFER_IN, quantity_delta=received_quantity,
                        reference=transfer.reference,
                        reason=f"Transferência recebida de {transfer.source_store.code}",
                        performed_by=request.user,
                    )
            transfer.status = StockTransfer.Status.DIVERGENT if divergent else StockTransfer.Status.RECEIVED
            transfer.received_by = request.user
            transfer.received_at = timezone.now()
            transfer.save(update_fields=("status", "received_by", "received_at"))
        return Response(StockTransferSerializer(self.get_queryset().get(pk=transfer.pk)).data)

    @action(detail=True, methods=("post",))
    def cancel(self, request, pk=None):
        transfer = self.get_object()
        if not accessible_stores(request.user).filter(pk=transfer.source_store_id).exists():
            raise ValidationError("Você não tem acesso à loja de origem.")
        with transaction.atomic():
            transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
            if transfer.status != StockTransfer.Status.DRAFT:
                raise ValidationError("Somente transferências em rascunho podem ser canceladas.")
            transfer.status = StockTransfer.Status.CANCELLED
            transfer.save(update_fields=("status",))
        return Response(StockTransferSerializer(self.get_queryset().get(pk=transfer.pk)).data)


class StockBalanceViewSet(ReadOnlyModelViewSet):
    queryset = StockBalance.objects.select_related("product", "store").all()
    serializer_class = StockBalanceSerializer

    def get_queryset(self):
        queryset = scope_by_store(super().get_queryset(), self.request.user,
                                  selected_store_id=self.request.headers.get("X-ERP-Store-ID"))
        reservation_model = apps.get_model("sales", "StockReservation")
        reserved = reservation_model.objects.filter(
            store_id=OuterRef("store_id"), product_id=OuterRef("product_id"), status="ACTIVE",
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).values(
            "store_id", "product_id",
        ).annotate(total=Sum("quantity")).values("total")[:1]
        quantity_field = DecimalField(max_digits=14, decimal_places=3)
        queryset = queryset.annotate(
            _reserved_quantity=Coalesce(Subquery(reserved, output_field=quantity_field),
                                        Value(0, output_field=quantity_field)),
        )
        return queryset.annotate(
            _available_quantity=ExpressionWrapper(F("quantity") - F("_reserved_quantity"),
                                                  output_field=quantity_field),
        )


class StockMovementViewSet(ReadOnlyModelViewSet):
    queryset = StockMovement.objects.select_related("product", "store").all()
    serializer_class = StockMovementSerializer

    def get_queryset(self):
        queryset = scope_by_store(super().get_queryset(), self.request.user,
                                  selected_store_id=self.request.headers.get("X-ERP-Store-ID"))
        kind = self.request.query_params.get("kind")
        if kind:
            queryset = queryset.filter(kind=kind)
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(product__name__icontains=search) | Q(product__sku__icontains=search)
                | Q(reference__icontains=search) | Q(reason__icontains=search),
            )
        for parameter, lookup in (("from", "created_at__date__gte"), ("to", "created_at__date__lte")):
            value = self.request.query_params.get(parameter)
            if value:
                date_value = parse_date(value)
                if date_value is None:
                    raise ValidationError({parameter: "Use uma data no formato AAAA-MM-DD."})
                queryset = queryset.filter(**{lookup: date_value})
        return queryset


class InventoryCountViewSet(ModelViewSet):
    queryset = InventoryCount.objects.select_related("store", "created_by", "completed_by").prefetch_related("items__product")
    serializer_class = InventoryCountSerializer
    http_method_names = ("get", "post", "head", "options")
    permission_map = {
        "create": {"POST": "inventory.add_inventorycount"},
        "complete": {"POST": "inventory.complete_inventorycount"},
        "cancel": {"POST": "inventory.cancel_inventorycount"},
    }

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user,
                              selected_store_id=self.request.headers.get("X-ERP-Store-ID"))

    def get_serializer_class(self):
        return InventoryCountCreateSerializer if self.action == "create" else InventoryCountSerializer

    def create(self, request, *args, **kwargs):
        payload = InventoryCountCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        selected = request.headers.get("X-ERP-Store-ID")
        if selected and str(data["store_id"]) != selected:
            raise ValidationError("A loja informada não corresponde à loja ativa.")
        store = accessible_stores(request.user).filter(pk=data["store_id"], active=True).select_related("workspace").first()
        if not store:
            raise ValidationError("Você não tem acesso à loja ativa ou ela está inativa.")
        product_ids = [item["product_id"] for item in data["items"]]
        products = set(Product.objects.filter(
            pk__in=product_ids, workspace_id=store.workspace_id, active=True,
        ).values_list("pk", flat=True))
        if products != set(product_ids):
            raise ValidationError({"items": "Todos os produtos devem estar ativos neste workspace."})
        with transaction.atomic():
            Store.objects.select_for_update().get(pk=store.pk)
            count = InventoryCount.objects.create(
                reference=data["reference"], store=store, notes=data.get("notes", ""),
                created_by=request.user,
            )
            balances = {row.product_id: row.quantity for row in StockBalance.objects.filter(
                store=store, product_id__in=product_ids,
            )}
            InventoryCountItem.objects.bulk_create([
                InventoryCountItem(
                    count=count, product_id=item["product_id"],
                    expected_quantity=balances.get(item["product_id"], 0),
                    counted_quantity=item["counted_quantity"],
                ) for item in data["items"]
            ])
        count = self.get_queryset().get(pk=count.pk)
        return Response(InventoryCountSerializer(count).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=("post",))
    def complete(self, request, pk=None):
        count = self.get_object()
        with transaction.atomic():
            count = InventoryCount.objects.select_for_update().select_related("store").get(pk=count.pk)
            if count.status != InventoryCount.Status.DRAFT:
                raise ValidationError("Somente inventários em contagem podem ser concluídos.")
            Store.objects.select_for_update().get(pk=count.store_id)
            count_items = list(count.items.select_related("product").select_for_update())
            product_ids = [item.product_id for item in count_items]
            if StockMovement.objects.filter(
                store_id=count.store_id, product_id__in=product_ids,
                created_at__gt=count.created_at,
            ).exists():
                raise ValidationError(
                    "Houve movimentação de estoque após iniciar esta contagem. Cancele-a e inicie um novo inventário para evitar sobrescrever vendas ou recebimentos."
                )
            for item in count_items:
                balance, _ = StockBalance.objects.select_for_update().get_or_create(
                    store_id=count.store_id, product_id=item.product_id, defaults={"quantity": 0},
                )
                reserved = active_reservation_quantity(item.product_id, count.store_id)
                if item.counted_quantity < reserved:
                    raise ValidationError(
                        f"A contagem de {item.product.sku} ({item.counted_quantity}) é menor que a quantidade reservada ({reserved})."
                    )
                variance = item.counted_quantity - balance.quantity
                if variance:
                    balance.quantity = item.counted_quantity
                    balance.save(update_fields=("quantity", "updated_at"))
                    StockMovement.objects.create(
                        product_id=item.product_id, store_id=count.store_id,
                        kind=StockMovement.Kind.INVENTORY_COUNT, quantity_delta=variance,
                        reference=count.reference, reason=f"Contagem de inventário: {count.reference}",
                        performed_by=request.user,
                    )
            count.status = InventoryCount.Status.COMPLETED
            count.completed_by = request.user
            count.completed_at = timezone.now()
            count.save(update_fields=("status", "completed_by", "completed_at"))
        return Response(InventoryCountSerializer(self.get_queryset().get(pk=count.pk)).data)

    @action(detail=True, methods=("post",))
    def cancel(self, request, pk=None):
        with transaction.atomic():
            count = InventoryCount.objects.select_for_update().get(pk=self.get_object().pk)
            if count.status != InventoryCount.Status.DRAFT:
                raise ValidationError("Somente inventários em contagem podem ser cancelados.")
            count.status = InventoryCount.Status.CANCELLED
            count.save(update_fields=("status",))
        return Response(InventoryCountSerializer(count).data)


class InventoryAdjustmentViewSet(GenericViewSet):
    serializer_class = InventoryAdjustmentSerializer
    permission_map = {"create": "inventory.adjust_stockbalance"}

    def create(self, request):
        payload = self.get_serializer(data=request.data)
        payload.is_valid(raise_exception=True)
        selected_store = request.headers.get("X-ERP-Store-ID")
        if selected_store and str(payload.validated_data["store_id"]) != selected_store:
            raise ValidationError("A loja informada não corresponde ao workspace selecionado.")
        store = accessible_stores(request.user).filter(pk=payload.validated_data["store_id"]).first()
        if not store:
            raise ValidationError("Você não tem acesso a esta loja.")
        if not Product.objects.filter(
            pk=payload.validated_data["product_id"], workspace=store.workspace,
        ).exists():
            raise ValidationError("O produto não pertence ao catálogo deste workspace.")
        try:
            movement_id = adjust_stock(port=DjangoInventoryAdapter(),
                                       actor_id=request.user.pk,
                                       **payload.validated_data)
        except InventoryRuleViolation as exc:
            raise ValidationError(str(exc)) from exc
        movement = StockMovement.objects.select_related("product", "store", "performed_by").get(pk=movement_id)
        return Response(StockMovementSerializer(movement).data, status=status.HTTP_201_CREATED)
