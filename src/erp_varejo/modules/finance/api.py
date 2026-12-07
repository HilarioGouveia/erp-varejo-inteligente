import hashlib
import hmac
import logging
import uuid
from datetime import datetime, time
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.db.models import Sum, Q
from django.utils.dateparse import parse_date
from django.utils import timezone
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet, ViewSet
from rest_framework.mixins import CreateModelMixin, ListModelMixin, RetrieveModelMixin
from rest_framework.viewsets import GenericViewSet
from erp_varejo.modules.inventory.models import Store
from erp_varejo.modules.sales.models import Sale, SaleItem, SaleReturnItem
from erp_varejo.modules.sales.models import CashSession
from erp_varejo.modules.security.access import accessible_stores, scope_by_store
from erp_varejo.config.observability import current_request_id

from .gateway import GatewayReconciliationError, reconcile_mercado_pago_attempt
from .models import (ChartOfAccount, CostCenter, FinancialTransaction, MercadoPagoAttempt,
                     MercadoPagoWebhookEvent, Payable, Receivable)
from .providers.mercadopago import MercadoPagoAdapter
from .serializers import (ChartOfAccountSerializer, CostCenterSerializer, ExpenseCreateSerializer,
                          FinancialTransactionSerializer, MercadoPagoAttemptSerializer,
                          PayableSerializer, ReceivableSerializer)


logger = logging.getLogger("erp_varejo.integrations.mercadopago")


def _workspace_ids_for_user(user, selected_store_id=None):
    stores = accessible_stores(user)
    if selected_store_id:
        stores = stores.filter(pk=selected_store_id)
    return list(stores.values_list("workspace_id", flat=True).distinct())


def _ensure_management_accounts(workspace_id):
    defaults = (
        (ChartOfAccount.SystemKey.INVENTORY, "SYS-1.01", "Estoque de mercadorias", ChartOfAccount.Group.INVENTORY_ASSET),
        (ChartOfAccount.SystemKey.SALES, "SYS-3.01", "Receita bruta de vendas", ChartOfAccount.Group.REVENUE),
        (ChartOfAccount.SystemKey.RETURNS, "SYS-3.02", "Devoluções de vendas", ChartOfAccount.Group.SALES_DEDUCTION),
        (ChartOfAccount.SystemKey.COGS, "SYS-4.01", "Custo das mercadorias vendidas", ChartOfAccount.Group.COST_OF_GOODS_SOLD),
    )
    for key, code, name, group in defaults:
        ChartOfAccount.objects.get_or_create(
            workspace_id=workspace_id, system_key=key,
            defaults={"code": code, "name": name, "group": group},
        )


class ChartOfAccountViewSet(ModelViewSet):
    queryset = ChartOfAccount.objects.select_related("parent", "workspace").all()
    serializer_class = ChartOfAccountSerializer
    permission_map = {
        "list": {"GET": "finance.view_chartofaccount"},
        "retrieve": {"GET": "finance.view_chartofaccount"},
        "create": {"POST": "finance.manage_chartofaccount"},
        "update": {"PUT": "finance.manage_chartofaccount"},
        "partial_update": {"PATCH": "finance.manage_chartofaccount"},
        "destroy": {"DELETE": "finance.manage_chartofaccount"},
    }

    def get_queryset(self):
        selected_store_id = self.request.headers.get("X-ERP-Store-ID")
        workspace_ids = _workspace_ids_for_user(self.request.user, selected_store_id)
        queryset = super().get_queryset().filter(workspace_id__in=workspace_ids)
        workspace_id = self.request.query_params.get("workspace_id")
        if workspace_id:
            queryset = queryset.filter(workspace_id=workspace_id)
        return queryset

    def list(self, request, *args, **kwargs):
        for workspace_id in self.get_queryset().values_list("workspace_id", flat=True).distinct():
            _ensure_management_accounts(workspace_id)
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        workspace_id = serializer.validated_data["workspace"].pk
        if workspace_id not in _workspace_ids_for_user(self.request.user):
            raise ValidationError({"workspace": "Você não tem acesso a este workspace."})
        parent = serializer.validated_data.get("parent")
        if parent and parent.workspace_id != workspace_id:
            raise ValidationError({"parent": "A conta superior precisa pertencer ao mesmo workspace."})
        serializer.save()

    def perform_update(self, serializer):
        if serializer.instance.system_key and serializer.validated_data.get("active", serializer.instance.active) is False:
            raise ValidationError({"active": "As contas de integração do sistema devem permanecer ativas."})
        workspace_id = serializer.validated_data.get("workspace", serializer.instance.workspace).pk
        if workspace_id not in _workspace_ids_for_user(self.request.user):
            raise ValidationError({"workspace": "Você não tem acesso a este workspace."})
        parent = serializer.validated_data.get("parent", serializer.instance.parent)
        if parent and parent.workspace_id != workspace_id:
            raise ValidationError({"parent": "A conta superior precisa pertencer ao mesmo workspace."})
        serializer.save()

    def perform_destroy(self, instance):
        if instance.system_key:
            raise ValidationError("As contas padrão usadas pela DRE não podem ser removidas.")
        instance.delete()


class CostCenterViewSet(ModelViewSet):
    queryset = CostCenter.objects.select_related("parent", "workspace", "store").all()
    serializer_class = CostCenterSerializer
    permission_map = {
        "list": {"GET": "finance.view_costcenter"},
        "retrieve": {"GET": "finance.view_costcenter"},
        "create": {"POST": "finance.manage_costcenter"},
        "update": {"PUT": "finance.manage_costcenter"},
        "partial_update": {"PATCH": "finance.manage_costcenter"},
        "destroy": {"DELETE": "finance.manage_costcenter"},
    }

    def get_queryset(self):
        workspace_ids = _workspace_ids_for_user(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        queryset = super().get_queryset().filter(workspace_id__in=workspace_ids)
        workspace_id = self.request.query_params.get("workspace_id")
        if workspace_id:
            queryset = queryset.filter(workspace_id=workspace_id)
        return queryset

    def perform_create(self, serializer):
        workspace_id = serializer.validated_data["workspace"].pk
        if workspace_id not in _workspace_ids_for_user(self.request.user):
            raise ValidationError({"workspace": "Você não tem acesso a este workspace."})
        parent = serializer.validated_data.get("parent")
        store = serializer.validated_data.get("store")
        if parent and parent.workspace_id != workspace_id:
            raise ValidationError({"parent": "O centro superior precisa pertencer ao mesmo workspace."})
        if store and store.workspace_id != workspace_id:
            raise ValidationError({"store": "A loja precisa pertencer ao mesmo workspace."})
        serializer.save()

    def perform_update(self, serializer):
        workspace_id = serializer.validated_data.get("workspace", serializer.instance.workspace).pk
        if workspace_id not in _workspace_ids_for_user(self.request.user):
            raise ValidationError({"workspace": "Você não tem acesso a este workspace."})
        parent = serializer.validated_data.get("parent", serializer.instance.parent)
        store = serializer.validated_data.get("store", serializer.instance.store)
        if parent and parent.workspace_id != workspace_id:
            raise ValidationError({"parent": "O centro superior precisa pertencer ao mesmo workspace."})
        if store and store.workspace_id != workspace_id:
            raise ValidationError({"store": "A loja precisa pertencer ao mesmo workspace."})
        serializer.save()


class ManagementDREViewSet(ViewSet):
    permission_map = {"statement": {"GET": "finance.view_financialtransaction"}}
    http_method_names = ("get", "head", "options")

    @action(detail=False, methods=["get"], url_path="statement")
    def statement(self, request):
        start = parse_date(request.query_params.get("from", ""))
        end = parse_date(request.query_params.get("to", ""))
        basis = request.query_params.get("basis", "competence").lower()
        if basis not in ("competence", "cash"):
            raise ValidationError({"basis": "Informe basis=competence ou basis=cash."})
        if not start or not end or start > end:
            raise ValidationError({"period": "Informe um período válido com data inicial e final (AAAA-MM-DD)."})
        selected_store_id = request.headers.get("X-ERP-Store-ID")
        scope = request.query_params.get("scope", "store")
        stores = accessible_stores(request.user)
        if scope == "workspace":
            workspace_id = request.query_params.get("workspace_id")
            if not workspace_id or not stores.filter(workspace_id=workspace_id).exists():
                raise ValidationError({"workspace_id": "Informe um workspace ao qual você tenha acesso."})
            stores = stores.filter(workspace_id=workspace_id)
        elif selected_store_id:
            stores = stores.filter(pk=selected_store_id)
        else:
            raise ValidationError({"store": "Selecione uma loja para consultar a DRE."})
        store_ids = list(stores.values_list("id", flat=True))
        workspace_ids = list(stores.values_list("workspace_id", flat=True).distinct())
        if not store_ids:
            raise ValidationError({"scope": "Não há lojas acessíveis para esta consulta."})
        for workspace_id in workspace_ids:
            _ensure_management_accounts(workspace_id)

        sales = Sale.objects.filter(store_id__in=store_ids, status=Sale.Status.COMPLETED,
                                    created_at__date__gte=start, created_at__date__lte=end)
        returns = SaleReturnItem.objects.filter(
            sale_return__sale__store_id__in=store_ids,
            sale_return__sale__status=Sale.Status.COMPLETED,
            sale_return__created_at__date__gte=start,
            sale_return__created_at__date__lte=end,
        ).select_related("sale_item", "sale_return", "sale_return__sale")
        if basis == "cash":
            cash_entries = FinancialTransaction.objects.filter(store_id__in=store_ids,
                occurred_at__date__range=(start, end))
            cash_revenue_entries = cash_entries.filter(
                direction=FinancialTransaction.Direction.INCOME,
            ).filter(Q(category__in=("SALE", "RECEIVABLE_SETTLEMENT")) | Q(account__group__in=(
                ChartOfAccount.Group.REVENUE, ChartOfAccount.Group.FINANCIAL_INCOME,
                ChartOfAccount.Group.OTHER_INCOME,
            )))
            gross_revenue = cash_revenue_entries.aggregate(
                total=Sum("amount"))["total"] or Decimal("0.00")
            from erp_varejo.modules.sales.models import SaleRefund
            refunded_ids = cash_entries.filter(source_type="SALE_REFUND").values_list("source_id", flat=True)
            cash_refunds = SaleRefund.objects.filter(pk__in=refunded_ids,
                payment__sale__status=Sale.Status.COMPLETED)
            return_amount = cash_refunds.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        else:
            gross_revenue = sales.aggregate(total=Sum("total"))["total"] or Decimal("0.00")
            return_amount = sum((item.amount for item in returns), Decimal("0.00"))
        centers = list(CostCenter.objects.filter(workspace_id__in=workspace_ids))
        center_names = {center.pk: center.name for center in centers}
        default_centers = {center.store_id: center for center in centers
                           if center.store_id in store_ids and center.is_default}
        center_lines = {}

        def center_line(center_id):
            if center_id not in center_lines:
                center_lines[center_id] = {
                    "cost_center_id": center_id,
                    "cost_center": center_names.get(center_id, "Sem centro de custo"),
                    "gross_revenue": Decimal("0.00"), "sales_returns": Decimal("0.00"),
                    "net_revenue": Decimal("0.00"), "cost_of_goods_sold": Decimal("0.00"),
                    "gross_profit": Decimal("0.00"), "operating_expenses": Decimal("0.00"),
                    "operating_result": Decimal("0.00"),
                }
            return center_lines[center_id]

        if basis == "cash":
            revenue_rows = cash_revenue_entries.values("store_id").annotate(total=Sum("amount"))
            for row in revenue_rows:
                center_id = default_centers.get(row["store_id"])
                center_line(center_id.pk if center_id else None)["gross_revenue"] += row["total"] or Decimal("0.00")
        else:
            for row in sales.values("store_id").annotate(total=Sum("total")):
                center_id = default_centers.get(row["store_id"])
                center_line(center_id.pk if center_id else None)["gross_revenue"] += row["total"] or Decimal("0.00")
        if basis == "cash":
            return_rows = cash_refunds.values("payment__sale__store_id").annotate(total=Sum("amount"))
            for row in return_rows:
                center_id = default_centers.get(row["payment__sale__store_id"])
                center_line(center_id.pk if center_id else None)["sales_returns"] += row["total"] or Decimal("0.00")
        else:
            for row in returns.values("sale_return__sale__store_id").annotate(total=Sum("amount")):
                center_id = default_centers.get(row["sale_return__sale__store_id"])
                center_line(center_id.pk if center_id else None)["sales_returns"] += row["total"] or Decimal("0.00")
        cogs = Decimal("0.00")
        missing_cost_snapshots = 0
        sold_store_ids = set((cash_revenue_entries
                              if basis == "cash" else sales).values_list("store_id", flat=True).distinct())
        unmapped_store_count = sum(1 for store_id in sold_store_ids if store_id not in default_centers)
        unassigned_cost_center_count = 0
        sale_items = SaleItem.objects.filter(sale__in=sales).select_related("sale").only(
            "quantity", "unit_cost_snapshot", "sale__store_id",
        )
        for item in sale_items.iterator():
            if item.unit_cost_snapshot is None:
                missing_cost_snapshots += 1
            else:
                cogs += item.cost_total
                center_id = default_centers.get(item.sale.store_id)
                center_line(center_id.pk if center_id else None)["cost_of_goods_sold"] += item.cost_total
        returned_cogs = Decimal("0.00")
        for item in returns.iterator():
            if item.sale_item.unit_cost_snapshot is None:
                missing_cost_snapshots += 1
            else:
                returned_cost = (item.quantity * item.sale_item.unit_cost_snapshot).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP,
                )
                returned_cogs += returned_cost
                center_id = default_centers.get(item.sale_return.sale.store_id)
                center_line(center_id.pk if center_id else None)["cost_of_goods_sold"] -= returned_cost
        cogs -= returned_cogs

        expense_groups = (ChartOfAccount.Group.OPERATING_EXPENSE, ChartOfAccount.Group.FINANCIAL_EXPENSE,
                          ChartOfAccount.Group.OTHER_EXPENSE)
        if basis == "cash":
            expense_base = FinancialTransaction.objects.filter(
                store_id__in=store_ids, direction=FinancialTransaction.Direction.EXPENSE,
                occurred_at__date__range=(start, end),
            ).filter(Q(source_type="MANUAL_EXPENSE") | Q(source_type="PAYABLE_SETTLEMENT", account__group__in=expense_groups))
            payable_expenses = Payable.objects.none()
        else:
            expense_base = FinancialTransaction.objects.filter(
                store_id__in=store_ids, direction=FinancialTransaction.Direction.EXPENSE,
                source_type="MANUAL_EXPENSE",
            ).filter(Q(competence_date__range=(start, end)) |
                     Q(competence_date__isnull=True, occurred_at__date__range=(start, end)))
            payable_expenses = Payable.objects.filter(store_id__in=store_ids, competence_date__range=(start, end))
        expenses = list(expense_base.filter(account__group__in=expense_groups).select_related(
            "account", "cost_center", "store")) + list(payable_expenses.filter(
                account__group__in=expense_groups).select_related("account", "cost_center", "store"))
        expense_total = Decimal("0.00")
        expense_lines = {}
        for entry in expenses:
            expense_total += entry.amount
            key = (entry.account_id, entry.cost_center_id)
            line = expense_lines.setdefault(key, {
                "account_code": entry.account.code, "account_name": entry.account.name,
                "account_group": entry.account.group,
                "cost_center_id": entry.cost_center_id,
                "cost_center": entry.cost_center.name if entry.cost_center_id else "Sem centro de custo",
                "amount": Decimal("0.00"),
            })
            line["amount"] += entry.amount
            center_id = entry.cost_center_id
            if center_id is None:
                default = default_centers.get(entry.store_id)
                center_id = default.pk if default else None
            if center_id is None:
                unassigned_cost_center_count += 1
            center_line(center_id)["operating_expenses"] += entry.amount
        unclassified = expense_base.filter(Q(account__isnull=True) | ~Q(account__group__in=expense_groups))
        unclassified_amount = unclassified.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        unclassified_count = unclassified.count()
        expense_total += unclassified_amount
        for entry in unclassified.select_related("cost_center", "store").iterator():
            center_id = entry.cost_center_id
            if center_id is None:
                default = default_centers.get(entry.store_id)
                center_id = default.pk if default else None
            if center_id is None:
                unassigned_cost_center_count += 1
            center_line(center_id)["operating_expenses"] += entry.amount
        if unclassified_amount:
            expense_lines[(None, None)] = {
                "account_code": "—", "account_name": "Despesas sem conta atribuída",
                "account_group": "UNCLASSIFIED", "cost_center_id": None,
                "cost_center": "Sem centro de custo", "amount": unclassified_amount,
            }

        net_revenue = gross_revenue - return_amount
        gross_profit = net_revenue - cogs
        operating_result = gross_profit - expense_total
        for line in center_lines.values():
            line["net_revenue"] = line["gross_revenue"] - line["sales_returns"]
            line["gross_profit"] = line["net_revenue"] - line["cost_of_goods_sold"]
            line["operating_result"] = line["gross_profit"] - line["operating_expenses"]
        system_accounts = {
            item.system_key: {"code": item.code, "name": item.name}
            for item in ChartOfAccount.objects.filter(workspace_id__in=workspace_ids,
                                                       system_key__in=ChartOfAccount.SystemKey.values)
        }
        lines = [
            {"section": "REVENUE", "account": system_accounts.get("SALES"), "label": "Receita bruta de vendas", "amount": gross_revenue},
            {"section": "SALES_DEDUCTION", "account": system_accounts.get("RETURNS"), "label": "Devoluções de vendas", "amount": -return_amount},
            {"section": "NET_REVENUE", "label": "Receita líquida", "amount": net_revenue},
            {"section": "COST_OF_GOODS_SOLD", "account": system_accounts.get("COGS"), "label": "CMV líquido de devoluções", "amount": -cogs},
            {"section": "GROSS_PROFIT", "label": "Resultado bruto", "amount": gross_profit},
        ]
        lines.extend({"section": item["account_group"], "account": {"code": item["account_code"], "name": item["account_name"]},
                      "label": item["account_name"], "cost_center": item["cost_center"], "amount": -item["amount"]}
                     for item in expense_lines.values())
        lines.append({"section": "OPERATING_RESULT", "label": "Resultado operacional", "amount": operating_result})
        return Response({
            "period": {"from": start, "to": end}, "scope": scope,
            "workspace_ids": workspace_ids, "store_ids": store_ids,
            "summary": {
                "gross_revenue": gross_revenue, "sales_returns": return_amount,
                "net_revenue": net_revenue, "cost_of_goods_sold": cogs,
                "gross_profit": gross_profit, "operating_expenses": expense_total,
                "operating_result": operating_result,
            },
            "lines": lines,
            "expense_lines": list(expense_lines.values()),
            "cost_center_lines": list(center_lines.values()),
            "data_quality": {"missing_unit_cost_snapshots": missing_cost_snapshots,
                             "unclassified_expense_count": unclassified_count,
                             "unclassified_expense_amount": unclassified_amount,
                             "unmapped_store_count": unmapped_store_count,
                             "unassigned_cost_center_count": unassigned_cost_center_count,
                             "is_complete": missing_cost_snapshots == 0 and unclassified_count == 0
                                           and unmapped_store_count == 0
                                           and unassigned_cost_center_count == 0},
            "basis": ("Regime de caixa pela data efetiva dos recebimentos e pagamentos; CMV e devoluções de estoque seguem a data da venda/devolução física. Não substitui a escrituração contábil oficial."
                      if basis == "cash" else
                      "Regime gerencial por competência; contas a pagar avulsas usam a data de competência informada. Compras de estoque não são despesa até a venda. Não substitui a escrituração contábil oficial."),
        })


class FinancialTransactionViewSet(ModelViewSet):
    queryset = FinancialTransaction.objects.select_related("store", "cash_session", "created_by").all()
    serializer_class = FinancialTransactionSerializer
    permission_map = {
        "list": {"GET": "finance.view_financialtransaction"},
        "summary": {"GET": "finance.view_financialtransaction"},
        "create": {"POST": "finance.create_financialtransaction"},
    }
    http_method_names = ("get", "post", "head", "options")

    def create(self, request, *args, **kwargs):
        payload = ExpenseCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        store_id = data.get("store_id") or request.headers.get("X-ERP-Store-ID")
        try:
            store = accessible_stores(request.user).get(pk=store_id, active=True)
        except (Store.DoesNotExist, TypeError, ValueError) as exc:
            raise ValidationError("Selecione uma loja ativa à qual você tem acesso.") from exc
        selected_store_id = request.headers.get("X-ERP-Store-ID")
        if selected_store_id and str(store.pk) != selected_store_id:
            raise ValidationError("A despesa precisa pertencer à loja ativa selecionada.")
        account = ChartOfAccount.objects.filter(
            pk=data["account_id"], workspace_id=store.workspace_id, active=True,
            group__in=(ChartOfAccount.Group.OPERATING_EXPENSE,
                       ChartOfAccount.Group.FINANCIAL_EXPENSE,
                       ChartOfAccount.Group.OTHER_EXPENSE),
        ).first()
        if account is None:
            raise ValidationError({"account_id": "Selecione uma conta de despesa ativa do workspace da loja."})
        cost_center_id = data.get("cost_center_id")
        if cost_center_id:
            center = CostCenter.objects.filter(
                pk=cost_center_id, workspace_id=store.workspace_id, active=True,
            ).first()
            if center is None or (center.store_id and center.store_id != store.pk):
                raise ValidationError({"cost_center_id": "O centro de custo não está ativo ou não pertence à loja."})
        else:
            center = CostCenter.objects.filter(store=store, is_default=True, active=True).first()
        session_id = None
        if data["payment_method"] == "CASH":
            register_id = data.get("cash_register_id") or request.headers.get("X-ERP-Cash-Register-ID")
            if not register_id:
                raise ValidationError({"cash_register_id": "Selecione o PDV para registrar uma despesa em dinheiro."})
            session = CashSession.objects.filter(
                cash_register_id=register_id, store=store, status=CashSession.Status.OPEN,
            ).first()
            if session is None:
                raise ValidationError({"cash_register_id": "Abra a sessão do PDV antes de lançar uma despesa em dinheiro."})
            session_id = session.pk
        from .ledger import record_financial_transaction
        entry = record_financial_transaction(
            store_id=store.pk, cash_session_id=session_id,
            direction=FinancialTransaction.Direction.EXPENSE, category=data["category"],
            amount=data["amount"], payment_method=data["payment_method"],
            reference=data.get("reference", ""), description=data["description"],
            source_type="MANUAL_EXPENSE",
            source_id=f"{store.pk}:{request.user.pk}:{data['idempotency_key']}",
            actor_id=request.user.pk, occurred_at=timezone.now(),
            account_id=account.pk, cost_center_id=center.pk if center else None,
            competence_date=data.get("competence_date") or timezone.localdate(),
        )
        return Response(self.get_serializer(entry).data, status=status.HTTP_201_CREATED)

    def get_queryset(self):
        workspace_scope = self.request.query_params.get("scope") == "workspace"
        queryset = scope_by_store(super().get_queryset(), self.request.user,
                                  selected_store_id=None if workspace_scope
                                  else self.request.headers.get("X-ERP-Store-ID"))
        workspace_id = self.request.query_params.get("workspace_id") if workspace_scope else None
        if workspace_scope and not workspace_id:
            raise ValidationError({"workspace_id": "Informe o workspace para consolidar os movimentos."})
        if workspace_id:
            queryset = queryset.filter(store__workspace_id=workspace_id)
        start = self.request.query_params.get("from")
        end = self.request.query_params.get("to")
        if start:
            parsed = parse_date(start)
            if parsed is None:
                raise ValidationError({"from": "Use uma data válida no formato AAAA-MM-DD."})
            queryset = queryset.filter(occurred_at__date__gte=parsed)
        if end:
            parsed = parse_date(end)
            if parsed is None:
                raise ValidationError({"to": "Use uma data válida no formato AAAA-MM-DD."})
            queryset = queryset.filter(occurred_at__date__lte=parsed)
        return queryset

    @action(detail=False, methods=["get"])
    def summary(self, request):
        queryset = self.get_queryset()
        totals = queryset.aggregate(
            income=Sum("amount", filter=Q(direction=FinancialTransaction.Direction.INCOME)),
            expense=Sum("amount", filter=Q(direction=FinancialTransaction.Direction.EXPENSE)),
        )
        income = totals["income"] or 0
        expense = totals["expense"] or 0
        return Response({
            "income": income,
            "expense": expense,
            "net": income - expense,
            "transactions": queryset.count(),
        })


class ReceivableViewSet(ListModelMixin, RetrieveModelMixin, CreateModelMixin, GenericViewSet):
    queryset = Receivable.objects.select_related("customer").all()
    serializer_class = ReceivableSerializer
    permission_map = {
        "create": {"POST": "finance.add_receivable"},
        "mark_paid": {"POST": "finance.settle_receivable"},
    }

    def get_queryset(self):
        queryset = scope_by_store(super().get_queryset().select_related("account", "cost_center", "store"),
                                  self.request.user,
                                  selected_store_id=self.request.headers.get("X-ERP-Store-ID"))
        for prefix, field in (("payment_date", "payment_date"), ("due_date", "due_date")):
            start = self.request.query_params.get(f"{prefix}_from")
            end = self.request.query_params.get(f"{prefix}_to")
            start_date = parse_date(start) if start else None
            end_date = parse_date(end) if end else None
            if start and start_date is None:
                raise ValidationError({f"{prefix}_from": "Use uma data válida no formato AAAA-MM-DD."})
            if end and end_date is None:
                raise ValidationError({f"{prefix}_to": "Use uma data válida no formato AAAA-MM-DD."})
            if start_date and end_date and start_date > end_date:
                raise ValidationError({prefix: "A data inicial deve ser anterior ou igual à data final."})
            if start_date:
                queryset = queryset.filter(**{f"{field}__gte": start_date})
            if end_date:
                queryset = queryset.filter(**{f"{field}__lte": end_date})
        customer_id = self.request.query_params.get("customer")
        if customer_id:
            try:
                customer_id = int(customer_id)
                if customer_id < 1:
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise ValidationError({"customer": "Informe um identificador de cliente válido."}) from exc
            queryset = queryset.filter(customer_id=customer_id)
        selected_status = self.request.query_params.get("status")
        if selected_status:
            valid_statuses = {value for value, _label in Receivable.Status.choices}
            selected_status = selected_status.upper()
            if selected_status not in valid_statuses:
                raise ValidationError({"status": "Situação inválida para consulta de recebíveis."})
            queryset = queryset.filter(status=selected_status)
        return queryset

    def perform_create(self, serializer):
        store = serializer.validated_data["store"]
        selected_store_id = self.request.headers.get("X-ERP-Store-ID")
        if selected_store_id and str(store.pk) != selected_store_id:
            raise ValidationError({"store": "A loja informada não corresponde à loja selecionada."})
        store = accessible_stores(self.request.user).filter(pk=store.pk, active=True).first()
        if store is None:
            raise ValidationError({"store": "Selecione uma loja ativa à qual você tenha acesso."})
        customer = serializer.validated_data["customer"]
        if not customer.active or customer.workspace_id != store.workspace_id:
            raise ValidationError({"customer": "Selecione um cliente ativo do workspace da loja."})
        account = serializer.validated_data["account"]
        if account.workspace_id != store.workspace_id:
            raise ValidationError({"account": "Selecione uma conta do plano de contas do workspace da loja."})
        if account.group not in (ChartOfAccount.Group.REVENUE, ChartOfAccount.Group.FINANCIAL_INCOME,
                                 ChartOfAccount.Group.OTHER_INCOME):
            raise ValidationError({"account": "Recebíveis devem usar uma conta classificada como receita."})
        cost_center = serializer.validated_data.get("cost_center")
        if cost_center and (cost_center.workspace_id != store.workspace_id
                            or (cost_center.store_id and cost_center.store_id != store.pk)):
            raise ValidationError({"cost_center": "Selecione um centro do workspace compatível com a loja."})
        serializer.save(store=store)

    @action(detail=True, methods=["post"], url_path="mark-paid")
    def mark_paid(self, request, pk=None):
        return _mark_paid(self.get_object(), request.user.pk, request.data)

    @action(detail=True, methods=["post"], url_path="mercadopago-checkout")
    def mercadopago_checkout(self, request, pk=None):
        with transaction.atomic():
            receivable = Receivable.objects.select_for_update().get(pk=self.get_object().pk)
            if receivable.status != Receivable.Status.OPEN or receivable.balance <= 0:
                raise ValidationError({"status": "Somente recebíveis abertos com saldo podem gerar checkout."})
            selected_store_id = request.headers.get("X-ERP-Store-ID")
            if selected_store_id and str(receivable.store_id or "") != selected_store_id:
                raise ValidationError("O recebível não pertence ao workspace selecionado.")
            if receivable.store_id and receivable.store.is_demo:
                raise ValidationError("Pagamentos Mercado Pago reais estão bloqueados no workspace de demonstração.")
            if MercadoPagoAttempt.objects.filter(
                receivable=receivable, status=MercadoPagoAttempt.Status.REVIEW,
            ).exists():
                raise ValidationError("Há uma tentativa divergente; faça a conciliação financeira antes de novo checkout.")
            latest = MercadoPagoAttempt.objects.filter(receivable=receivable).first()
            if latest and latest.status == MercadoPagoAttempt.Status.PENDING and latest.checkout_url:
                if latest.amount != receivable.balance:
                    raise ValidationError("O checkout pendente tem outro valor. Cancele a order antes de gerar outra.")
                return Response(_attempt_payload(latest))
            if latest and latest.status == MercadoPagoAttempt.Status.CANCELLING:
                raise ValidationError("O cancelamento da order ainda está em andamento.")
            if latest and latest.status == MercadoPagoAttempt.Status.CREATING:
                raise ValidationError("A criação do checkout ainda está em andamento. Aguarde e tente novamente.")
            can_retry_same_order = latest and latest.status == MercadoPagoAttempt.Status.FAILED and not latest.order_id
            if latest and latest.status == MercadoPagoAttempt.Status.PENDING:
                attempt = latest
            elif can_retry_same_order:
                attempt = latest
            else:
                attempt = MercadoPagoAttempt.objects.create(
                    receivable=receivable,
                    external_reference=f"erp-{uuid.uuid4().hex}",
                    amount=receivable.balance,
                    created_by=request.user,
                )
            attempt.status = MercadoPagoAttempt.Status.CREATING
            attempt.create_attempt_count += 1
            attempt.last_attempt_at = timezone.now()
            attempt.failure_message = ""
            attempt.save(update_fields=("status", "create_attempt_count", "last_attempt_at", "failure_message", "updated_at"))

        # Keep the network call outside the database transaction. Reusing the
        # same idempotency key makes retries safe if the provider call times out.
        try:
            result = MercadoPagoAdapter().create_checkout(attempt, f"Recebível {receivable.reference}")
        except APIException as exc:
            with transaction.atomic():
                attempt = MercadoPagoAttempt.objects.select_for_update().get(pk=attempt.pk)
                if attempt.status == MercadoPagoAttempt.Status.CREATING:
                    attempt.status = MercadoPagoAttempt.Status.FAILED
                    attempt.provider_status = getattr(exc, "provider_status", "ERROR") or "ERROR"
                    attempt.failure_message = "Falha ao criar checkout. É possível tentar novamente com a mesma chave idempotente."
                    attempt.save(update_fields=("status", "provider_status", "failure_message", "updated_at"))
            raise
        checkout_url = result.get("checkout_url") or result.get("init_point")
        order_id = result.get("id")
        if not checkout_url or not order_id:
            with transaction.atomic():
                current = MercadoPagoAttempt.objects.select_for_update().get(pk=attempt.pk)
                if current.status == MercadoPagoAttempt.Status.CREATING:
                    current.status = MercadoPagoAttempt.Status.FAILED
                    current.order_id = str(order_id or "") or None
                    current.provider_status = str(result.get("status", "invalid_response"))[:40]
                    current.failure_message = "O Mercado Pago não retornou o identificador e a URL do checkout."
                    current.save(update_fields=("status", "order_id", "provider_status", "failure_message", "updated_at"))
            raise APIException("O Mercado Pago não retornou a URL ou o identificador do checkout.")
        with transaction.atomic():
            attempt = MercadoPagoAttempt.objects.select_for_update().get(pk=attempt.pk)
            if attempt.status == MercadoPagoAttempt.Status.CREATING:
                attempt.order_id = str(order_id)
                attempt.checkout_url = checkout_url
                attempt.status = MercadoPagoAttempt.Status.PENDING
                attempt.provider_status = str(result.get("status", "created"))[:40]
                attempt.failure_message = ""
                attempt.save(update_fields=("order_id", "checkout_url", "status", "provider_status", "failure_message", "updated_at"))
        return Response(_attempt_payload(attempt))


class PayableViewSet(ListModelMixin, RetrieveModelMixin, CreateModelMixin, GenericViewSet):
    queryset = Payable.objects.select_related("supplier", "account", "cost_center", "store").all()
    serializer_class = PayableSerializer
    permission_map = {"create": {"POST": "finance.add_payable"},
                      "mark_paid": {"POST": "finance.settle_payable"}}

    def get_queryset(self):
        queryset = scope_by_store(super().get_queryset(), self.request.user,
                                  selected_store_id=self.request.headers.get("X-ERP-Store-ID"))
        for prefix in ("payment_date", "due_date"):
            start, end = self.request.query_params.get(f"{prefix}_from"), self.request.query_params.get(f"{prefix}_to")
            start_date, end_date = parse_date(start) if start else None, parse_date(end) if end else None
            if start and start_date is None:
                raise ValidationError({f"{prefix}_from": "Use uma data válida no formato AAAA-MM-DD."})
            if end and end_date is None:
                raise ValidationError({f"{prefix}_to": "Use uma data válida no formato AAAA-MM-DD."})
            if start_date and end_date and start_date > end_date:
                raise ValidationError({prefix: "A data inicial deve ser anterior ou igual à data final."})
            if start_date:
                queryset = queryset.filter(**{f"{prefix}__gte": start_date})
            if end_date:
                queryset = queryset.filter(**{f"{prefix}__lte": end_date})
        supplier_id = self.request.query_params.get("supplier")
        if supplier_id:
            try:
                supplier_id = int(supplier_id)
                if supplier_id < 1: raise ValueError
            except (TypeError, ValueError) as exc:
                raise ValidationError({"supplier": "Informe um identificador de fornecedor válido."}) from exc
            queryset = queryset.filter(supplier_id=supplier_id)
        selected_status = self.request.query_params.get("status")
        if selected_status:
            selected_status = selected_status.upper()
            if selected_status not in {value for value, _label in Payable.Status.choices}:
                raise ValidationError({"status": "Situação inválida para consulta de contas a pagar."})
            queryset = queryset.filter(status=selected_status)
        return queryset

    def perform_create(self, serializer):
        store = serializer.validated_data["store"]
        selected_store_id = self.request.headers.get("X-ERP-Store-ID")
        if selected_store_id and str(store.pk) != selected_store_id:
            raise ValidationError({"store": "A loja informada não corresponde à loja selecionada."})
        store = accessible_stores(self.request.user).filter(pk=store.pk, active=True).first()
        if store is None:
            raise ValidationError({"store": "Selecione uma loja ativa à qual você tenha acesso."})
        supplier = serializer.validated_data["supplier"]
        if not supplier.active or supplier.workspace_id != store.workspace_id:
            raise ValidationError({"supplier": "Selecione um fornecedor ativo do workspace da loja."})
        account = serializer.validated_data["account"]
        if account.workspace_id != store.workspace_id:
            raise ValidationError({"account": "Selecione uma conta do plano de contas do workspace da loja."})
        if account.group not in (ChartOfAccount.Group.OPERATING_EXPENSE, ChartOfAccount.Group.FINANCIAL_EXPENSE,
                                 ChartOfAccount.Group.OTHER_EXPENSE):
            raise ValidationError({"account": "Contas a pagar devem usar uma conta classificada como despesa."})
        center = serializer.validated_data.get("cost_center")
        if center and (center.workspace_id != store.workspace_id or (center.store_id and center.store_id != store.pk)):
            raise ValidationError({"cost_center": "Selecione um centro do workspace compatível com a loja."})
        serializer.save(store=store)

    @action(detail=True, methods=["post"], url_path="mark-paid")
    def mark_paid(self, request, pk=None):
        return _mark_paid(self.get_object(), request.user.pk, request.data)


class MercadoPagoAttemptViewSet(ReadOnlyModelViewSet):
    queryset = MercadoPagoAttempt.objects.select_related("receivable", "receivable__store").all()
    serializer_class = MercadoPagoAttemptSerializer
    permission_map = {"cancel": {"POST": "finance.cancel_mercadopagoattempt"}}

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user, "receivable__store",
                              self.request.headers.get("X-ERP-Store-ID"))

    @action(detail=True, methods=["post"], url_path="reconcile")
    def reconcile(self, request, pk=None):
        attempt = self.get_object()
        if attempt.receivable.store_id and attempt.receivable.store.is_demo:
            raise ValidationError("Conciliação real do Mercado Pago está bloqueada no workspace de demonstração.")
        if not attempt.order_id:
            raise ValidationError("A tentativa ainda não tem order para consultar. Tente gerar o checkout novamente.")
        provider_order = MercadoPagoAdapter().get_order(attempt.order_id)
        try:
            attempt = reconcile_mercado_pago_attempt(attempt.pk, provider_order)
        except GatewayReconciliationError as exc:
            raise ValidationError(str(exc)) from exc
        return Response(self.get_serializer(attempt).data)

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        attempt = self.get_object()
        if attempt.receivable.store_id and attempt.receivable.store.is_demo:
            raise ValidationError("Cancelamento real do Mercado Pago está bloqueado no workspace de demonstração.")
        with transaction.atomic():
            attempt = MercadoPagoAttempt.objects.select_for_update().get(pk=attempt.pk)
            if attempt.status == MercadoPagoAttempt.Status.CANCELLED:
                return Response(self.get_serializer(attempt).data)
            if attempt.status != MercadoPagoAttempt.Status.PENDING:
                raise ValidationError("Somente orders pendentes podem ser canceladas.")
            if not attempt.order_id:
                attempt.status = MercadoPagoAttempt.Status.CANCELLED
                attempt.save(update_fields=("status", "updated_at"))
                return Response(self.get_serializer(attempt).data)
            attempt.status = MercadoPagoAttempt.Status.CANCELLING
            attempt.cancel_attempt_count += 1
            attempt.last_attempt_at = timezone.now()
            attempt.save(update_fields=("status", "cancel_attempt_count", "last_attempt_at", "updated_at"))

        adapter = MercadoPagoAdapter()
        provider_status = ""
        try:
            provider_order = adapter.get_order(attempt.order_id)
            provider_status = str(provider_order.get("status", ""))
            if provider_status == "processed":
                try:
                    attempt = reconcile_mercado_pago_attempt(attempt.pk, provider_order)
                except GatewayReconciliationError as exc:
                    raise ValidationError(str(exc)) from exc
                return Response(self.get_serializer(attempt).data, status=409)
            if provider_status in ("cancelled", "canceled"):
                cancel_result = provider_order
            elif provider_status in ("created", "action_required"):
                cancel_result = adapter.cancel_order(attempt.order_id, attempt.cancel_idempotency_key)
            else:
                raise ValidationError("O Mercado Pago não permite cancelar esta order no estado atual.")
        except ValidationError:
            with transaction.atomic():
                current = MercadoPagoAttempt.objects.select_for_update().get(pk=attempt.pk)
                if current.status == MercadoPagoAttempt.Status.CANCELLING:
                    current.status = MercadoPagoAttempt.Status.PENDING
                    current.provider_status = provider_status[:40] or current.provider_status
                    current.failure_message = "A order não pode ser cancelada neste estado."
                    current.save(update_fields=("status", "provider_status", "failure_message", "updated_at"))
            raise
        except APIException as exc:
            with transaction.atomic():
                current = MercadoPagoAttempt.objects.select_for_update().get(pk=attempt.pk)
                if current.status == MercadoPagoAttempt.Status.CANCELLING:
                    current.status = MercadoPagoAttempt.Status.PENDING
                    current.provider_status = getattr(exc, "provider_status", current.provider_status) or current.provider_status
                    current.failure_message = "Falha ao cancelar a order; é seguro retentar com a mesma chave idempotente."
                    current.save(update_fields=("status", "provider_status", "failure_message", "updated_at"))
            raise
        with transaction.atomic():
            attempt = MercadoPagoAttempt.objects.select_for_update().get(pk=attempt.pk)
            if attempt.status != MercadoPagoAttempt.Status.CANCELLING:
                return Response(self.get_serializer(attempt).data)
            if str(cancel_result.get("status", "")) in ("cancelled", "canceled"):
                attempt.status = MercadoPagoAttempt.Status.CANCELLED
                attempt.provider_status = str(cancel_result.get("status"))[:40]
                attempt.failure_message = ""
            else:
                attempt.status = MercadoPagoAttempt.Status.PENDING
                attempt.provider_status = str(cancel_result.get("status", ""))[:40]
                attempt.failure_message = "O cancelamento ainda não foi confirmado pelo Mercado Pago."
            attempt.save(update_fields=("status", "provider_status", "failure_message", "updated_at"))
        return Response(self.get_serializer(attempt).data)


@transaction.atomic
def _mark_paid(entry, actor_id, payload=None):
    entry = entry.__class__.objects.select_for_update().get(pk=entry.pk)
    if entry.status != entry.Status.OPEN:
        raise ValidationError({"status": "Somente lançamentos abertos podem ser liquidados."})
    payload = payload or {}
    if not hasattr(payload, "get"):
        raise ValidationError({"detail": "Envie os dados da liquidação como um objeto."})
    allowed_methods = {choice for choice, _label in entry.SettlementMethod.choices}
    method = str(payload.get("payment_method") or entry.SettlementMethod.MANUAL).upper()
    reference = str(payload.get("payment_reference") or "").strip()
    payment_date = parse_date(str(payload.get("payment_date") or timezone.localdate()))
    if payment_date is None:
        raise ValidationError({"payment_date": "Informe uma data válida no formato AAAA-MM-DD."})
    if method not in allowed_methods:
        raise ValidationError({"payment_method": "Informe uma forma de pagamento válida."})
    if len(reference) > 120:
        raise ValidationError({"payment_reference": "A referência deve ter no máximo 120 caracteres."})
    if isinstance(entry, Receivable):
        if entry.balance <= 0:
            raise ValidationError({"status": "O recebível não possui saldo para liquidação."})
        active_attempt = MercadoPagoAttempt.objects.filter(
            receivable=entry,
            status__in=(MercadoPagoAttempt.Status.CREATING, MercadoPagoAttempt.Status.PENDING,
                        MercadoPagoAttempt.Status.CANCELLING, MercadoPagoAttempt.Status.REVIEW),
        ).exists()
        if active_attempt:
            raise ValidationError({
                "status": "Há uma tentativa Mercado Pago pendente ou em conciliação. Concilie ou cancele a order antes da baixa manual."
            })
        if method == entry.SettlementMethod.MERCADO_PAGO:
            raise ValidationError({"payment_method": "Pagamentos Mercado Pago devem ser confirmados pela conciliação do gateway."})
        entry.settled_amount = entry.balance
    else:
        entry.settled_amount = entry.amount
    entry.settlement_method = method
    entry.settlement_reference = reference
    entry.status = entry.Status.PAID
    entry.paid_at = timezone.now()
    entry.payment_date = payment_date
    entry.paid_by_id = actor_id
    entry.save(update_fields=("status", "paid_at", "payment_date", "paid_by", "settled_amount",
                              "settlement_method", "settlement_reference"))
    if isinstance(entry, Receivable):
        from erp_varejo.modules.sales.adapters import DjangoSalesAdapter
        from erp_varejo.modules.sales.models import SalePayment
        sale_payment = SalePayment.objects.filter(receivable=entry).first()
        if sale_payment:
            DjangoSalesAdapter().award_loyalty_points(sale_payment.sale_id, actor_id)
        from .ledger import record_receivable_settlement
        record_receivable_settlement(entry, actor_id)
    else:
        from .ledger import record_payable_settlement
        record_payable_settlement(entry, actor_id)
    serializer = ReceivableSerializer if isinstance(entry, Receivable) else PayableSerializer
    return Response(serializer(entry).data)


def _attempt_payload(attempt):
    return {
        "id": attempt.pk,
        "provider": "mercadopago",
        "status": attempt.status,
        "amount": attempt.amount,
        "checkout_url": attempt.checkout_url,
        "external_reference": attempt.external_reference,
        "provider_status": attempt.provider_status,
        "failure_message": attempt.failure_message,
    }


def _valid_mp_signature(signature, request_id, data_id, secret):
    if not all((signature, request_id, data_id, secret)):
        return False
    parts = dict(part.split("=", 1) for part in signature.split(",") if "=" in part)
    timestamp, received = parts.get("ts"), parts.get("v1")
    if not timestamp or not received:
        return False
    manifest = f"id:{data_id.lower()};request-id:{request_id};ts:{timestamp};"
    expected = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received)


@api_view(["POST"])
@permission_classes([AllowAny])
def mercadopago_webhook(request):
    data_id = request.query_params.get("data.id")
    payload = request.data if isinstance(request.data, dict) else {}
    webhook_data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    if not data_id:
        data_id = str(webhook_data.get("id", ""))
    if not _valid_mp_signature(
        request.headers.get("x-signature"), request.headers.get("x-request-id"),
        str(data_id or ""), settings.MERCADO_PAGO_WEBHOOK_SECRET,
    ):
        logger.warning(
            "webhook_rejected request_id=%s provider=mercadopago reason=invalid_signature",
            current_request_id(),
        )
        return Response({"detail": "Assinatura inválida."}, status=401)

    provider_order = MercadoPagoAdapter().get_order(str(data_id))
    external_reference = provider_order.get("external_reference")
    event_id = str(payload.get("id") or data_id)[:100]
    action_name = str(payload.get("action", "order.updated"))[:50]
    event_key = f"{event_id}:{action_name}"
    with transaction.atomic():
        event, _ = MercadoPagoWebhookEvent.objects.get_or_create(
            event_key=event_key, defaults={"order_id": str(data_id)},
        )
        if event.processed_at:
            return Response(status=200)
        attempt = MercadoPagoAttempt.objects.select_for_update().filter(
            external_reference=external_reference,
        ).select_related("receivable").first()
        if attempt:
            try:
                reconcile_mercado_pago_attempt(attempt.pk, provider_order)
            except GatewayReconciliationError as exc:
                return Response({"detail": str(exc)}, status=409)
            event.processed_at = timezone.now()
            event.save(update_fields=("processed_at",))
        else:
            event.processed_at = timezone.now()
            event.save(update_fields=("processed_at",))
    return Response(status=200)
