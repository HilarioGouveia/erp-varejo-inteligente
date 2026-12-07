from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.utils import timezone

from erp_varejo.modules.customers.models import Customer
from erp_varejo.modules.inventory.models import Store
import uuid
from erp_varejo.modules.suppliers.models import Supplier
from erp_varejo.modules.workspaces.models import Workspace


class ChartOfAccount(models.Model):
    class Group(models.TextChoices):
        INVENTORY_ASSET = "INVENTORY_ASSET", "Ativo de estoque"
        REVENUE = "REVENUE", "Receitas"
        SALES_DEDUCTION = "SALES_DEDUCTION", "Deduções de vendas"
        COST_OF_GOODS_SOLD = "COST_OF_GOODS_SOLD", "Custo das mercadorias vendidas"
        OPERATING_EXPENSE = "OPERATING_EXPENSE", "Despesas operacionais"
        FINANCIAL_EXPENSE = "FINANCIAL_EXPENSE", "Despesas financeiras"
        OTHER_EXPENSE = "OTHER_EXPENSE", "Outras despesas"
        FINANCIAL_INCOME = "FINANCIAL_INCOME", "Receitas financeiras"
        OTHER_INCOME = "OTHER_INCOME", "Outras receitas"

    class SystemKey(models.TextChoices):
        INVENTORY = "INVENTORY", "Estoque de mercadorias"
        SALES = "SALES", "Vendas"
        RETURNS = "RETURNS", "Devoluções de vendas"
        COGS = "COGS", "CMV"

    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="chart_of_accounts")
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=120)
    group = models.CharField(max_length=24, choices=Group.choices)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    system_key = models.CharField(max_length=12, choices=SystemKey.choices, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("code", "name")
        constraints = [
            models.UniqueConstraint(fields=("workspace", "code"), name="uniq_account_code_workspace"),
            models.UniqueConstraint(fields=("workspace", "system_key"), condition=~Q(system_key=""),
                                    name="uniq_system_account_workspace"),
        ]
        permissions = [("manage_chartofaccount", "Can manage the management chart of accounts")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class CostCenter(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="cost_centers")
    store = models.ForeignKey(Store, null=True, blank=True, on_delete=models.PROTECT,
                              related_name="cost_centers")
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=120)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("code", "name")
        constraints = [
            models.UniqueConstraint(fields=("workspace", "code"), name="uniq_cost_center_code_workspace"),
            models.UniqueConstraint(fields=("store",), condition=Q(is_default=True) & Q(store__isnull=False),
                                    name="uniq_default_cost_center_store"),
        ]
        permissions = [("manage_costcenter", "Can manage cost centers")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Receivable(models.Model):
    class SettlementMethod(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        CASH = "CASH", "Dinheiro"
        PIX = "PIX", "PIX"
        CARD = "CARD", "Cartão"
        BANK_TRANSFER = "BANK_TRANSFER", "Transferência bancária"
        MERCADO_PAGO = "MERCADO_PAGO", "Mercado Pago"
        OTHER = "OTHER", "Outro"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Aberto"
        PAID = "PAID", "Pago"
        CREDITED = "CREDITED", "Compensado por devolução"
        CANCELLED = "CANCELLED", "Cancelado"

    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT)
    store = models.ForeignKey(Store, null=True, blank=True, on_delete=models.PROTECT, related_name="receivables")
    account = models.ForeignKey("finance.ChartOfAccount", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="receivables")
    cost_center = models.ForeignKey("finance.CostCenter", null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="receivables")
    reference = models.CharField(max_length=64, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    credited_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    due_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_date = models.DateField(null=True, blank=True)
    settled_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    settlement_method = models.CharField(max_length=20, choices=SettlementMethod.choices, blank=True)
    settlement_reference = models.CharField(max_length=120, blank=True)
    paid_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="paid_receivables")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(credited_amount__lte=models.F("amount")),
                                              name="receivable_credit_lte_amount")]
        permissions = [("settle_receivable", "Can settle a receivable")]

    @property
    def balance(self):
        if self.status != self.Status.OPEN:
            return Decimal("0.00")
        return self.amount - self.credited_amount


class Payable(models.Model):
    class SettlementMethod(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        CASH = "CASH", "Dinheiro"
        PIX = "PIX", "PIX"
        CARD = "CARD", "Cartão"
        BANK_TRANSFER = "BANK_TRANSFER", "Transferência bancária"
        OTHER = "OTHER", "Outro"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Aberto"
        PAID = "PAID", "Pago"
        CANCELLED = "CANCELLED", "Cancelado"

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT)
    store = models.ForeignKey(Store, null=True, blank=True, on_delete=models.PROTECT, related_name="payables")
    account = models.ForeignKey("finance.ChartOfAccount", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="payables")
    cost_center = models.ForeignKey("finance.CostCenter", null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="payables")
    reference = models.CharField(max_length=64, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField()
    competence_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_date = models.DateField(null=True, blank=True)
    settled_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    settlement_method = models.CharField(max_length=20, choices=SettlementMethod.choices, blank=True)
    settlement_reference = models.CharField(max_length=120, blank=True)
    paid_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="paid_payables")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("settle_payable", "Can settle a payable")]


class ReceivableCredit(models.Model):
    receivable = models.ForeignKey(Receivable, on_delete=models.PROTECT, related_name="credits")
    reference = models.CharField(max_length=96, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=240)
    created_by = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL,
                                   related_name="receivable_credits")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0),
                                              name="receivable_credit_amount_positive")]


class MercadoPagoAttempt(models.Model):
    class Status(models.TextChoices):
        CREATING = "CREATING", "Criação em andamento"
        PENDING = "PENDING", "Pendente"
        PAID = "PAID", "Pago"
        FAILED = "FAILED", "Falhou"
        CANCELLED = "CANCELLED", "Cancelado"
        REVIEW = "REVIEW", "Requer conciliação manual"
        CANCELLING = "CANCELLING", "Cancelamento em andamento"

    receivable = models.ForeignKey(Receivable, on_delete=models.PROTECT, related_name="mercado_pago_attempts")
    external_reference = models.CharField(max_length=64, unique=True)
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cancel_idempotency_key = models.UUIDField(default=uuid.uuid4, editable=False)
    order_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    checkout_url = models.URLField(max_length=1000, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    provider_status = models.CharField(max_length=40, blank=True)
    payment_transaction_id = models.CharField(max_length=80, blank=True)
    create_attempt_count = models.PositiveSmallIntegerField(default=0)
    cancel_attempt_count = models.PositiveSmallIntegerField(default=0)
    reconcile_attempt_count = models.PositiveSmallIntegerField(default=0)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    last_reconciled_at = models.DateTimeField(null=True, blank=True)
    failure_message = models.CharField(max_length=240, blank=True)
    reconciliation_issue = models.CharField(max_length=240, blank=True)
    provider_snapshot = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        permissions = [
            ("create_payment_checkout", "Can create Mercado Pago checkouts"),
            ("reconcile_mercadopagoattempt", "Can reconcile a Mercado Pago payment"),
            ("cancel_mercadopagoattempt", "Can cancel an unpaid Mercado Pago order"),
        ]


class MercadoPagoWebhookEvent(models.Model):
    event_key = models.CharField(max_length=160, unique=True)
    order_id = models.CharField(max_length=80)
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class FinancialTransaction(models.Model):
    class Direction(models.TextChoices):
        INCOME = "INCOME", "Entrada"
        EXPENSE = "EXPENSE", "Saída"

    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="financial_transactions")
    cash_session = models.ForeignKey("sales.CashSession", null=True, blank=True,
                                     on_delete=models.PROTECT, related_name="financial_transactions")
    account = models.ForeignKey(ChartOfAccount, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="financial_transactions")
    cost_center = models.ForeignKey(CostCenter, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="financial_transactions")
    direction = models.CharField(max_length=8, choices=Direction.choices)
    category = models.CharField(max_length=40)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(max_length=20, blank=True)
    reference = models.CharField(max_length=120, blank=True)
    description = models.CharField(max_length=240, blank=True)
    source_type = models.CharField(max_length=32)
    source_id = models.CharField(max_length=80)
    occurred_at = models.DateTimeField(default=timezone.now)
    competence_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="financial_transactions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-occurred_at", "-pk")
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="financial_transaction_amount_positive"),
            models.UniqueConstraint(fields=("source_type", "source_id"), name="uniq_financial_source_event"),
        ]
        permissions = [("create_financialtransaction", "Can record a financial expense")]
