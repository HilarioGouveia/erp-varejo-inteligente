from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin
from rest_framework.viewsets import GenericViewSet

from erp_varejo.modules.inventory.models import Store
from erp_varejo.modules.suppliers.models import Supplier
from erp_varejo.modules.finance.models import ChartOfAccount, CostCenter
from erp_varejo.modules.security.access import accessible_stores, scope_by_store

from .adapters import DjangoPurchasingAdapter
from .application import (PurchaseNotFound, PurchaseRuleViolation,
                          create_purchase_order, receive_purchase_order)
from .models import PurchaseOrder, PurchaseReceivingSettings, PurchaseReceipt
from .serializers import (PurchaseOrderCreateSerializer, PurchaseOrderItemInputSerializer,
                          PurchaseOrderSerializer, PurchaseReceiptInputSerializer,
                          PurchaseReceiptSerializer)


class PurchaseOrderViewSet(ListModelMixin, RetrieveModelMixin, GenericViewSet):
    queryset = PurchaseOrder.objects.select_related("supplier", "store").prefetch_related(
        "items__product", "receipts__items__order_item__product",
    ).all()
    serializer_class = PurchaseOrderSerializer
    permission_map = {
        "receive": {"POST": "purchasing.receive_purchaseorder"},
        "receiving_settings": {
            "GET": "purchasing.view_purchaseorder",
            "PATCH": "purchasing.change_purchaseorder",
        },
    }

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user,
                              selected_store_id=self.request.headers.get("X-ERP-Store-ID"))

    def create(self, request):
        payload = PurchaseOrderCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        selected_store = request.headers.get("X-ERP-Store-ID")
        if selected_store and str(data["store_id"]) != selected_store:
            raise ValidationError("A loja informada não corresponde ao workspace selecionado.")
        items = PurchaseOrderItemInputSerializer(data=data["items"], many=True)
        items.is_valid(raise_exception=True)
        product_ids = [item["product_id"] for item in items.validated_data]
        if len(product_ids) != len(set(product_ids)):
            raise ValidationError({"items": "Cada produto deve aparecer uma única vez no pedido."})
        try:
            store = accessible_stores(request.user).get(pk=data["store_id"], active=True)
            supplier = Supplier.objects.get(
                pk=data["supplier_id"], active=True, workspace=store.workspace,
            )
        except (Supplier.DoesNotExist, Store.DoesNotExist) as exc:
            raise ValidationError("Fornecedor ou loja inexistente/inativo.") from exc
        try:
            order_id = create_purchase_order(port=DjangoPurchasingAdapter(),
                                             reference=data["reference"], supplier_id=supplier.pk,
                                             store_id=store.pk, due_date=data["due_date"],
                                             items=items.validated_data, actor_id=request.user.pk)
        except PurchaseRuleViolation as exc:
            raise ValidationError(str(exc)) from exc
        order = self.get_queryset().get(pk=order_id)
        return Response(PurchaseOrderSerializer(order).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="receive")
    def receive(self, request, pk=None):
        order = self.get_object()
        payload = PurchaseReceiptInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        account_id = data.get("account_id")
        cost_center_id = data.get("cost_center_id")
        settings_row, effective_account, effective_center = self._receiving_defaults(order.store)
        account_id = account_id or (effective_account.pk if effective_account else None)
        if "cost_center_id" not in data:
            cost_center_id = effective_center.pk if effective_center else None
        account = ChartOfAccount.objects.filter(
            pk=account_id, workspace_id=order.store.workspace_id, active=True,
            group=ChartOfAccount.Group.INVENTORY_ASSET,
        ).first()
        if account is None:
            raise ValidationError({"account_id": "Selecione uma conta ativa do tipo Ativo de estoque."})
        center = None
        if cost_center_id:
            center = CostCenter.objects.filter(
                pk=cost_center_id, workspace_id=order.store.workspace_id, active=True,
            ).first()
            if center is None or (center.store_id and center.store_id != order.store_id):
                raise ValidationError({"cost_center_id": "O centro de custo está inativo ou pertence a outra loja."})
        try:
            receipt_id = receive_purchase_order(
                port=DjangoPurchasingAdapter(), order_id=order.pk, actor_id=request.user.pk,
                items=data["items"], account_id=account.pk,
                cost_center_id=center.pk if center else None,
                idempotency_key=str(data["idempotency_key"]),
            )
        except PurchaseNotFound as exc:
            raise NotFound(str(exc)) from exc
        except PurchaseRuleViolation as exc:
            raise ValidationError(str(exc)) from exc
        order = self.get_queryset().get(pk=order.pk)
        receipt = PurchaseReceipt.objects.select_related("account", "cost_center", "payable").prefetch_related(
            "items__order_item__product",
        ).get(pk=receipt_id)
        return Response({"order": PurchaseOrderSerializer(order).data,
                         "receipt": PurchaseReceiptSerializer(receipt).data}, status=status.HTTP_201_CREATED)

    def _receiving_defaults(self, store):
        account, _ = ChartOfAccount.objects.get_or_create(
            workspace_id=store.workspace_id, system_key=ChartOfAccount.SystemKey.INVENTORY,
            defaults={"code": "SYS-1.01", "name": "Estoque de mercadorias",
                      "group": ChartOfAccount.Group.INVENTORY_ASSET},
        )
        settings_row, _ = PurchaseReceivingSettings.objects.get_or_create(
            workspace_id=store.workspace_id, defaults={"default_account": account},
        )
        selected_account = settings_row.default_account or account
        if (selected_account.workspace_id != store.workspace_id or not selected_account.active
                or selected_account.group != ChartOfAccount.Group.INVENTORY_ASSET):
            selected_account = account
        center = settings_row.default_cost_center
        if center and (center.workspace_id != store.workspace_id or not center.active
                       or (center.store_id and center.store_id != store.pk)):
            center = None
        if center is None:
            center = CostCenter.objects.filter(store=store, active=True, is_default=True).first()
        return settings_row, selected_account, center

    @action(detail=False, methods=["get", "patch"], url_path="receiving-settings")
    def receiving_settings(self, request):
        store_id = request.headers.get("X-ERP-Store-ID") or request.query_params.get("store_id")
        stores = accessible_stores(request.user)
        store = stores.filter(pk=store_id).select_related("workspace").first() if store_id else None
        workspace_id = store.workspace_id if store else request.query_params.get("workspace_id")
        if not workspace_id or not stores.filter(workspace_id=workspace_id).exists():
            raise ValidationError({"workspace_id": "Selecione uma loja/workspace ao qual você tenha acesso."})
        if store is None:
            store = stores.filter(workspace_id=workspace_id).select_related("workspace").first()
        settings_row, default_account, default_center = self._receiving_defaults(store)
        if request.method == "PATCH":
            account_id = request.data.get("default_account_id", default_account.pk)
            account = ChartOfAccount.objects.filter(
                pk=account_id, workspace_id=workspace_id, active=True,
                group=ChartOfAccount.Group.INVENTORY_ASSET,
            ).first()
            if account is None:
                raise ValidationError({"default_account_id": "Escolha uma conta ativa do tipo Ativo de estoque."})
            if "default_cost_center_id" in request.data:
                center_id = request.data.get("default_cost_center_id")
                center = CostCenter.objects.filter(
                    pk=center_id, workspace_id=workspace_id, active=True,
                ).first() if center_id else None
                if center_id and (center is None or (center.store_id and center.store_id != store.pk)):
                    raise ValidationError({"default_cost_center_id": "Escolha um centro ativo do workspace e compatível com a loja."})
            else:
                center = settings_row.default_cost_center
            settings_row.default_account = account
            settings_row.default_cost_center = center
            settings_row.save(update_fields=("default_account", "default_cost_center", "updated_at"))
            default_account, default_center = account, center or CostCenter.objects.filter(
                store=store, is_default=True, active=True,
            ).first()
        return Response({
            "workspace": workspace_id, "store": store.pk,
            "default_account_id": default_account.pk if default_account else None,
            "default_cost_center_id": default_center.pk if default_center else None,
            "default_account_name": default_account.name if default_account else "",
            "default_cost_center_name": default_center.name if default_center else "",
        })
