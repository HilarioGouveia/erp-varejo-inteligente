from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet
from rest_framework.viewsets import ModelViewSet
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from erp_varejo.modules.customers.models import Customer
from erp_varejo.modules.catalog.models import Product as StoreProduct
from erp_varejo.modules.inventory.models import Store
from erp_varejo.modules.security.access import accessible_stores, scope_by_store
from erp_varejo.modules.finance.gateway import (
    GatewayReconciliationError,
    process_mercado_pago_refund,
    reconcile_mercado_pago_refund,
)
from erp_varejo.modules.finance.models import FinancialTransaction

from .application import SaleNotFound, SaleRuleViolation, cancel_sale, checkout, return_sale
from .order_application import (SalesOrderNotFound, SalesOrderRuleViolation,
                                cancel_order, complete_order, create_sales_order,
                                fulfill_order, prepare_order, record_order_payment,
                                reserve_order)
from .adapters import DjangoSalesAdapter, DjangoSalesOrderAdapter
from .models import CashRegister, CashSession, Sale, SalePayment, SaleRefund, SaleReturn, SalesOrder
from .serializers import (CheckoutPaymentSerializer, CheckoutSerializer,
                          CashRegisterSerializer,
                          SaleCancellationSerializer, SaleReturnCreateSerializer,
                          SaleReturnSerializer, SaleSerializer,
                          SalesOrderCancellationSerializer, SalesOrderCreateSerializer,
                          SalesOrderPaymentSerializer, SalesOrderSerializer)


def _active_cash_session_id(request, store_id):
    register_id = request.headers.get("X-ERP-Cash-Register-ID")
    if not register_id:
        return None
    session = CashSession.objects.filter(
        cash_register_id=register_id, store_id=store_id, status=CashSession.Status.OPEN,
    ).only("pk").first()
    return session.pk if session else None


class CashRegisterViewSet(ModelViewSet):
    queryset = CashRegister.objects.select_related("store").all()
    serializer_class = CashRegisterSerializer
    http_method_names = ("get", "post", "patch", "head", "options")
    permission_map = {
        "list": {"GET": "sales.view_cashsession"},
        "retrieve": {"GET": "sales.view_cashsession"},
        "create": {"POST": "sales.manage_cashregister"},
        "partial_update": {"PATCH": "sales.manage_cashregister"},
    }

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user,
                              selected_store_id=self.request.headers.get("X-ERP-Store-ID"))

    def perform_create(self, serializer):
        store_id = serializer.validated_data.pop("store_id", None) or self.request.headers.get("X-ERP-Store-ID")
        try:
            store = accessible_stores(self.request.user).get(pk=store_id, active=True)
        except (Store.DoesNotExist, TypeError, ValueError) as exc:
            raise ValidationError("Selecione uma loja ativa à qual você tem acesso.") from exc
        if CashRegister.objects.filter(store=store, code=serializer.validated_data["code"]).exists():
            raise ValidationError({"code": "Este código de PDV já está cadastrado nesta loja."})
        serializer.save(store=store)

    def perform_update(self, serializer):
        register = self.get_object()
        active = serializer.validated_data.get("active", register.active)
        if not active and register.sessions.filter(status=CashSession.Status.OPEN).exists():
            raise ValidationError({"active": "Feche a sessão deste PDV antes de desativá-lo."})
        serializer.save()


class SaleViewSet(ReadOnlyModelViewSet):
    queryset = Sale.objects.select_related("store", "customer", "canceled_by").prefetch_related(
        "items", "payments__refunds", "returns__items", "returns__refunds").all()
    serializer_class = SaleSerializer

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user,
                              selected_store_id=self.request.headers.get("X-ERP-Store-ID"))

    def get_required_permission(self, request):
        if getattr(self, "action", None) != "cash_session":
            return None
        if request.method == "GET":
            return "sales.view_sale"
        return "sales.open_cashsession" if request.data.get("action") == "OPEN" else "sales.close_cashsession"

    @action(detail=False, methods=["get", "post"], url_path="cash-session")
    @transaction.atomic
    def cash_session(self, request):
        store_id = request.headers.get("X-ERP-Store-ID")
        try:
            store = accessible_stores(request.user).get(pk=store_id, active=True)
        except (Store.DoesNotExist, TypeError, ValueError) as exc:
            raise ValidationError("Selecione uma loja válida para operar o caixa.") from exc
        register_id = request.headers.get("X-ERP-Cash-Register-ID") or request.data.get("cash_register_id")
        if register_id:
            register = CashRegister.objects.filter(pk=register_id, store=store, active=True).first()
            if register is None:
                raise ValidationError("Selecione um caixa ativo desta loja.")
        else:
            register = CashRegister.objects.filter(store=store, active=True).order_by("code").first()
            if register is None:
                code = "PDV-01"
                suffix = 1
                while CashRegister.objects.filter(store=store, code=code).exists():
                    suffix += 1
                    code = f"PDV-{suffix:02d}"
                register = CashRegister.objects.create(store=store, code=code, name=f"Caixa {suffix:02d}")
        registers = list(CashRegister.objects.filter(store=store, active=True).order_by("code"))
        session = CashSession.objects.select_for_update().filter(
            cash_register=register, status=CashSession.Status.OPEN,
        ).first()
        if request.method == "GET":
            if session is None:
                session = CashSession.objects.filter(cash_register=register, status=CashSession.Status.CLOSED).first()
            return Response(self._cash_session_data(session, registers, register.pk))
        action_name = request.data.get("action")
        if action_name == "OPEN":
            if session:
                raise ValidationError("Já existe uma sessão aberta neste PDV.")
            try:
                amount = Decimal(str(request.data.get("opening_amount", "0")))
            except (InvalidOperation, TypeError):
                raise ValidationError({"opening_amount": "Informe um valor inicial válido."})
            if not amount.is_finite() or amount < 0 or amount > Decimal("9999999999.99") or amount.as_tuple().exponent < -2:
                raise ValidationError({"opening_amount": "O valor inicial deve ser positivo ou zero, com até duas casas decimais."})
            try:
                session = CashSession.objects.create(store=store, cash_register=register,
                                                     opened_by=request.user, opening_amount=amount)
            except IntegrityError as exc:
                raise ValidationError("Outro operador abriu este caixa neste momento.") from exc
            if amount > 0:
                from erp_varejo.modules.finance.ledger import record_financial_transaction
                record_financial_transaction(
                    store_id=store.pk, cash_session_id=session.pk, direction="INCOME", category="CASH_OPENING",
                    amount=amount, payment_method="CASH", reference=register.code,
                    description=f"Fundo inicial do {register.name}", source_type="CASH_SESSION_OPENING",
                    source_id=session.pk, actor_id=request.user.pk, occurred_at=session.opened_at,
                )
            return Response(self._cash_session_data(session, registers, register.pk), status=status.HTTP_201_CREATED)
        if action_name == "CLOSE":
            if not session:
                raise ValidationError("Não há sessão aberta neste PDV.")
            try:
                counted = Decimal(str(request.data.get("counted_cash", "")))
            except (InvalidOperation, TypeError):
                raise ValidationError({"counted_cash": "Informe o valor contado no caixa."})
            if not counted.is_finite() or counted < 0 or counted > Decimal("9999999999.99") or counted.as_tuple().exponent < -2:
                raise ValidationError({"counted_cash": "O valor contado deve ser positivo ou zero, com até duas casas decimais."})
            cash_movements = FinancialTransaction.objects.filter(
                cash_session=session, payment_method="CASH",
            ).aggregate(
                income=Sum("amount", filter=Q(direction=FinancialTransaction.Direction.INCOME)
                           & ~Q(category="CASH_OPENING")),
                expense=Sum("amount", filter=Q(direction=FinancialTransaction.Direction.EXPENSE)),
            )
            cash_income = cash_movements["income"] or Decimal("0.00")
            cash_expense = cash_movements["expense"] or Decimal("0.00")
            expected = session.opening_amount + cash_income - cash_expense
            session.status = CashSession.Status.CLOSED
            session.closed_by = request.user
            session.closed_at = timezone.now()
            session.expected_cash = expected
            session.counted_cash = counted
            session.variance = counted - expected
            session.closing_notes = str(request.data.get("notes", ""))[:240]
            session.save(update_fields=("status", "closed_by", "closed_at", "expected_cash", "counted_cash", "variance", "closing_notes"))
            if session.variance:
                from erp_varejo.modules.finance.ledger import record_financial_transaction
                record_financial_transaction(
                    store_id=store.pk, cash_session_id=session.pk,
                    direction="INCOME" if session.variance > 0 else "EXPENSE", category="CASH_VARIANCE",
                    amount=abs(session.variance), payment_method="CASH", reference=register.code,
                    description=f"Diferença de fechamento do {register.name}",
                    source_type="CASH_SESSION_VARIANCE", source_id=session.pk,
                    actor_id=request.user.pk, occurred_at=session.closed_at,
                )
            return Response(self._cash_session_data(session, registers, register.pk))
        raise ValidationError({"action": "Informe OPEN ou CLOSE."})

    @staticmethod
    def _cash_session_data(session, registers=None, cash_register_id=None):
        registers = registers or []
        open_register_ids = set(CashSession.objects.filter(
            cash_register_id__in=[row.pk for row in registers], status=CashSession.Status.OPEN,
        ).values_list("cash_register_id", flat=True))
        register_data = [
            {"id": row.pk, "code": row.code, "name": row.name, "is_open": row.pk in open_register_ids}
            for row in registers
        ]
        if not session:
            return {"is_open": False, "session": None,
                    "cash_register_id": cash_register_id or (registers[0].pk if registers else None),
                    "registers": register_data}
        return {"is_open": session.status == CashSession.Status.OPEN,
                "cash_register_id": session.cash_register_id,
                "registers": register_data, "session": {
            "id": session.pk, "store": session.store_id, "status": session.status,
            "cash_register": session.cash_register_id,
            "cash_register_code": session.cash_register.code,
            "cash_register_name": session.cash_register.name,
            "opened_by": session.opened_by.get_username() if session.opened_by else None,
            "opened_at": session.opened_at, "opening_amount": session.opening_amount,
            "closed_by": session.closed_by.get_username() if session.closed_by else None,
            "closed_at": session.closed_at, "expected_cash": session.expected_cash,
            "counted_cash": session.counted_cash, "variance": session.variance,
            "closing_notes": session.closing_notes,
        }}

    @action(detail=False, methods=["post"], url_path="checkout")
    def checkout(self, request):
        payload = CheckoutSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        payment_payload = CheckoutPaymentSerializer(data=data["payments"], many=True)
        payment_payload.is_valid(raise_exception=True)
        try:
            store = accessible_stores(request.user).get(pk=data["store_id"], active=True)
            customer = Customer.objects.get(
                pk=data["customer_id"], active=True, workspace=store.workspace,
            ) if data.get("customer_id") else None
        except (Store.DoesNotExist, Customer.DoesNotExist) as exc:
            raise ValidationError("Loja ou cliente inexistente/inativo.") from exc
        selected_store_id = request.headers.get("X-ERP-Store-ID")
        if selected_store_id and str(store.pk) != selected_store_id:
            raise ValidationError("A loja informada não corresponde ao workspace selecionado.")
        register_id = request.headers.get("X-ERP-Cash-Register-ID")
        cash_session = None
        if register_id:
            cash_session = CashSession.objects.filter(
                cash_register_id=register_id, store=store, status=CashSession.Status.OPEN,
            ).first()
            if cash_session is None:
                raise ValidationError("Abra a sessão do caixa selecionado antes de concluir a venda.")
        else:
            open_sessions = CashSession.objects.filter(store=store, status=CashSession.Status.OPEN)
            if open_sessions.count() == 1:
                cash_session = open_sessions.select_related("cash_register").first()
            elif open_sessions.exists():
                raise ValidationError("Há vários PDVs abertos nesta loja; informe X-ERP-Cash-Register-ID para identificar o terminal.")
            else:
                raise ValidationError("Abra uma sessão de caixa antes de concluir uma venda no PDV.")
        if cash_session.store_id != store.pk:
            raise ValidationError("A sessão de caixa selecionada não pertence à loja da venda.")
        try:
            sale_id = checkout(port=DjangoSalesAdapter(cash_session_id=cash_session.pk if cash_session else None), reference=data["reference"],
                               store_id=store.pk, customer_id=customer.pk if customer else None,
                               items=data["items"], payments=payment_payload.validated_data,
                               actor_id=request.user.pk)
        except SaleRuleViolation as exc:
            raise ValidationError(str(exc)) from exc
        sale = self.get_queryset().get(pk=sale_id)
        return Response(SaleSerializer(sale).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        payload = SaleCancellationSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        cash_session_id = _active_cash_session_id(request, self.get_object().store_id)
        try:
            sale_id = cancel_sale(port=DjangoSalesAdapter(cash_session_id=cash_session_id), sale_id=int(pk),
                                  reason=payload.validated_data["reason"],
                                  actor_id=request.user.pk)
        except SaleNotFound as exc:
            raise NotFound(str(exc)) from exc
        except SaleRuleViolation as exc:
            raise ValidationError(str(exc)) from exc
        sale = self.get_queryset().get(pk=sale_id)
        return Response(SaleSerializer(sale).data)

    @action(detail=True, methods=["get", "post"], url_path="returns")
    def returns(self, request, pk=None):
        sale = self.get_object()
        if request.method == "GET":
            data = SaleReturnSerializer(sale.returns.all(), many=True).data
            return Response(data)
        payload = SaleReturnCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        cash_session_id = _active_cash_session_id(request, sale.store_id)
        try:
            return_id = return_sale(port=DjangoSalesAdapter(cash_session_id=cash_session_id), sale_id=sale.pk,
                                    reason=payload.validated_data["reason"],
                                    items=payload.validated_data["items"],
                                    actor_id=request.user.pk)
        except SaleNotFound as exc:
            raise NotFound(str(exc)) from exc
        except SaleRuleViolation as exc:
            raise ValidationError(str(exc)) from exc
        returned = SaleReturn.objects.prefetch_related("items", "refunds").get(pk=return_id)
        return Response(SaleReturnSerializer(returned).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"],
            url_path=r"refunds/(?P<refund_id>[^/.]+)/process")
    def process_refund(self, request, pk=None, refund_id=None):
        sale = self.get_object()
        refund = SaleRefund.objects.filter(pk=refund_id, payment__sale=sale).first()
        if not refund:
            raise NotFound("Reembolso não encontrado para esta venda.")
        refund = process_mercado_pago_refund(refund.pk, request.user.pk)
        return Response(SaleRefundSerializer(refund).data)

    @action(detail=True, methods=["post"],
            url_path=r"refunds/(?P<refund_id>[^/.]+)/reconcile")
    def reconcile_refund(self, request, pk=None, refund_id=None):
        sale = self.get_object()
        refund = SaleRefund.objects.filter(pk=refund_id, payment__sale=sale).first()
        if not refund:
            raise NotFound("Reembolso não encontrado para esta venda.")
        try:
            refund = reconcile_mercado_pago_refund(refund.pk, request.user.pk)
        except GatewayReconciliationError as exc:
            raise ValidationError(str(exc)) from exc
        return Response(SaleRefundSerializer(refund).data)


class SalesOrderViewSet(ModelViewSet):
    queryset = SalesOrder.objects.select_related("store", "customer", "created_by", "sale").prefetch_related(
        "items__product", "items__reservations", "events__actor").all()
    serializer_class = SalesOrderSerializer
    http_method_names = ("get", "post", "head", "options")
    permission_map = {
        "create": {"POST": "sales.add_salesorder"},
        "reserve": {"POST": "sales.reserve_salesorder"},
        "prepare": {"POST": "sales.prepare_salesorder"},
        "fulfill": {"POST": "sales.fulfill_salesorder"},
        "complete": {"POST": "sales.complete_salesorder"},
        "cancel": {"POST": "sales.cancel_salesorder"},
        "record_payment": {"POST": "sales.record_salesorderpayment"},
    }

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user,
                              selected_store_id=self.request.headers.get("X-ERP-Store-ID"))

    def create(self, request, *args, **kwargs):
        payload = SalesOrderCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        selected = request.headers.get("X-ERP-Store-ID")
        if selected and str(data["store_id"]) != selected:
            raise ValidationError("A loja do pedido não corresponde à loja selecionada.")
        store = accessible_stores(request.user).filter(pk=data["store_id"], active=True).select_related("workspace").first()
        if not store:
            raise ValidationError("Você não tem acesso a esta loja ativa.")
        customer = None
        if data.get("customer_id"):
            customer = Customer.objects.filter(
                pk=data["customer_id"], active=True, workspace_id=store.workspace_id,
            ).first()
            if not customer:
                raise ValidationError("O cliente não pertence ao workspace da loja ou está inativo.")
        product_ids = [item["product_id"] for item in data["items"]]
        products = {product.pk: product for product in StoreProduct.objects.filter(
            pk__in=product_ids, workspace_id=store.workspace_id, active=True,
        )}
        if len(products) != len(product_ids):
            raise ValidationError({"items": "Todos os produtos devem estar ativos e pertencer ao workspace da loja."})
        prepared_items = []
        for item in data["items"]:
            product = products[item["product_id"]]
            prepared_items.append({**item, "unit_price": product.sale_price})
        address = data.get("delivery_address", {})
        existing = SalesOrder.objects.filter(
            workspace_id=store.workspace_id, channel=data["channel"],
            external_reference=data["external_reference"],
        ).prefetch_related("items").first()
        if existing:
            if self._same_external_order(existing, store, customer, data, prepared_items):
                return Response(SalesOrderSerializer(existing).data, status=status.HTTP_200_OK)
            return Response({"detail": "A referência externa já existe com conteúdo diferente."},
                            status=status.HTTP_409_CONFLICT)
        try:
            with transaction.atomic():
                order_id = create_sales_order(
                    port=DjangoSalesOrderAdapter(), workspace_id=store.workspace_id,
                    store_id=store.pk, customer_id=customer.pk if customer else None,
                    channel=data["channel"], external_reference=data["external_reference"],
                    fulfillment=data["fulfillment"], delivery_address=address,
                    items=prepared_items, actor_id=request.user.pk,
                )
        except IntegrityError:
            existing = SalesOrder.objects.filter(
                workspace_id=store.workspace_id, channel=data["channel"],
                external_reference=data["external_reference"],
            ).prefetch_related("items").first()
            if existing and self._same_external_order(existing, store, customer, data, prepared_items):
                return Response(SalesOrderSerializer(existing).data, status=status.HTTP_200_OK)
            return Response({"detail": "A referência externa já existe com conteúdo diferente."},
                            status=status.HTTP_409_CONFLICT)
        order = self.get_queryset().get(pk=order_id)
        return Response(SalesOrderSerializer(order).data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _same_external_order(existing, store, customer, data, items):
        existing_items = {item.product_id: item for item in existing.items.all()}
        return (
            existing.store_id == store.pk
            and existing.customer_id == (customer.pk if customer else None)
            and existing.fulfillment == data["fulfillment"]
            and existing.delivery_address == data.get("delivery_address", {})
            and len(existing_items) == len(items)
            and all(item["product_id"] in existing_items
                    and existing_items[item["product_id"]].quantity == item["quantity"]
                    and existing_items[item["product_id"]].discount == item["discount"]
                    for item in items)
        )

    def _run_order_action(self, action, order, request):
        port = DjangoSalesOrderAdapter()
        try:
            if action == "reserve":
                reserve_order(port=port, order_id=order.pk, actor_id=request.user.pk)
                return None
            if action == "prepare":
                prepare_order(port=port, order_id=order.pk, actor_id=request.user.pk)
                return None
            if action == "fulfill":
                fulfill_order(port=port, order_id=order.pk, actor_id=request.user.pk)
                return None
            if action == "complete":
                return complete_order(port=port, order_id=order.pk, actor_id=request.user.pk)
            if action == "cancel":
                payload = SalesOrderCancellationSerializer(data=request.data)
                payload.is_valid(raise_exception=True)
                cancel_order(port=port, order_id=order.pk,
                             reason=payload.validated_data["reason"], actor_id=request.user.pk)
                return None
            if action == "record_payment":
                payload = SalesOrderPaymentSerializer(data=request.data)
                payload.is_valid(raise_exception=True)
                record_order_payment(port=port, order_id=order.pk,
                                     status=payload.validated_data["status"],
                                     method=payload.validated_data.get("method", ""),
                                     actor_id=request.user.pk)
                return None
        except SalesOrderNotFound as exc:
            raise NotFound(str(exc)) from exc
        except SalesOrderRuleViolation as exc:
            raise ValidationError(str(exc)) from exc

    def _action_response(self, request, pk, action):
        order = self.get_object()
        sale_id = self._run_order_action(action, order, request)
        refreshed = self.get_queryset().get(pk=order.pk)
        response = SalesOrderSerializer(refreshed).data
        if sale_id:
            response["sale_detail_url"] = f"/api/v1/sales/{sale_id}/"
        return Response(response)

    @action(detail=True, methods=("post",))
    def reserve(self, request, pk=None):
        return self._action_response(request, pk, "reserve")

    @action(detail=True, methods=("post",))
    def prepare(self, request, pk=None):
        return self._action_response(request, pk, "prepare")

    @action(detail=True, methods=("post",))
    def fulfill(self, request, pk=None):
        return self._action_response(request, pk, "fulfill")

    @action(detail=True, methods=("post",))
    def complete(self, request, pk=None):
        return self._action_response(request, pk, "complete")

    @action(detail=True, methods=("post",))
    def cancel(self, request, pk=None):
        return self._action_response(request, pk, "cancel")

    @action(detail=True, methods=("post",), url_path="record-payment")
    def record_payment(self, request, pk=None):
        return self._action_response(request, pk, "record_payment")

