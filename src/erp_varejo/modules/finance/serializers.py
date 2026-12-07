from decimal import Decimal
import uuid

from rest_framework import serializers

from erp_varejo.modules.customers.models import Customer
from erp_varejo.modules.inventory.models import Store
from erp_varejo.modules.suppliers.models import Supplier
from .models import (ChartOfAccount, CostCenter, FinancialTransaction, MercadoPagoAttempt,
                     Payable, Receivable)


class ChartOfAccountSerializer(serializers.ModelSerializer):
    group_display = serializers.CharField(source="get_group_display", read_only=True)

    class Meta:
        model = ChartOfAccount
        fields = ("id", "workspace", "code", "name", "group", "group_display", "parent", "system_key", "active")
        read_only_fields = ("id", "system_key")

    def validate(self, attrs):
        instance = self.instance
        workspace = attrs.get("workspace", instance.workspace if instance else None)
        parent = attrs.get("parent", instance.parent if instance else None)
        system_key = attrs.get("system_key", instance.system_key if instance else "")
        group = attrs.get("group", instance.group if instance else None)
        if parent and workspace and parent.workspace_id != workspace.pk:
            raise serializers.ValidationError({"parent": "A conta superior precisa pertencer ao mesmo workspace."})
        if instance and parent and parent.pk == instance.pk:
            raise serializers.ValidationError({"parent": "Uma conta não pode ser superior a si mesma."})
        required_group = {
            ChartOfAccount.SystemKey.INVENTORY: ChartOfAccount.Group.INVENTORY_ASSET,
            ChartOfAccount.SystemKey.SALES: ChartOfAccount.Group.REVENUE,
            ChartOfAccount.SystemKey.RETURNS: ChartOfAccount.Group.SALES_DEDUCTION,
            ChartOfAccount.SystemKey.COGS: ChartOfAccount.Group.COST_OF_GOODS_SOLD,
        }.get(system_key)
        if required_group and group != required_group:
            raise serializers.ValidationError({"group": "O grupo não pode divergir da classificação automática desta conta."})
        return attrs


class CostCenterSerializer(serializers.ModelSerializer):
    store_name = serializers.CharField(source="store.name", read_only=True, allow_null=True)

    class Meta:
        model = CostCenter
        fields = ("id", "workspace", "store", "store_name", "code", "name", "parent", "active", "is_default")
        read_only_fields = ("id",)

    def validate(self, attrs):
        instance = self.instance
        workspace = attrs.get("workspace", instance.workspace if instance else None)
        parent = attrs.get("parent", instance.parent if instance else None)
        store = attrs.get("store", instance.store if instance else None)
        is_default = attrs.get("is_default", instance.is_default if instance else False)
        if parent and workspace and parent.workspace_id != workspace.pk:
            raise serializers.ValidationError({"parent": "O centro superior precisa pertencer ao mesmo workspace."})
        if instance and parent and parent.pk == instance.pk:
            raise serializers.ValidationError({"parent": "Um centro não pode ser superior a si mesmo."})
        if store and workspace and store.workspace_id != workspace.pk:
            raise serializers.ValidationError({"store": "A loja precisa pertencer ao mesmo workspace."})
        if is_default and not store:
            raise serializers.ValidationError({"store": "Um centro padrão precisa estar associado a uma loja."})
        if is_default and store:
            conflicts = CostCenter.objects.filter(store=store, is_default=True)
            if instance:
                conflicts = conflicts.exclude(pk=instance.pk)
            if conflicts.exists():
                raise serializers.ValidationError({"is_default": "Esta loja já tem um centro de custo padrão."})
        return attrs


class FinancialTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinancialTransaction
        fields = ("id", "store", "cash_session", "account", "cost_center", "competence_date",
                  "direction", "category", "amount", "payment_method", "reference", "description",
                  "source_type", "source_id", "occurred_at", "created_by")
        read_only_fields = fields


class ExpenseCreateSerializer(serializers.Serializer):
    idempotency_key = serializers.UUIDField(required=False, default=uuid.uuid4)
    store_id = serializers.IntegerField(min_value=1, required=False)
    category = serializers.CharField(max_length=40, trim_whitespace=True)
    account_id = serializers.IntegerField(min_value=1)
    cost_center_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    competence_date = serializers.DateField(required=False)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    payment_method = serializers.ChoiceField(choices=("CASH", "PIX", "CARD", "BANK_TRANSFER", "OTHER"))
    reference = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    description = serializers.CharField(max_length=240, trim_whitespace=True)
    cash_register_id = serializers.IntegerField(min_value=1, required=False)

    def validate_category(self, value):
        if not value.strip():
            raise serializers.ValidationError("Informe uma categoria para a despesa.")
        return value.strip().upper()


class MercadoPagoAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = MercadoPagoAttempt
        fields = (
            "id", "receivable", "external_reference", "order_id", "checkout_url", "amount", "status",
            "provider_status", "payment_transaction_id", "create_attempt_count", "cancel_attempt_count",
            "reconcile_attempt_count",
            "last_attempt_at", "last_reconciled_at", "failure_message", "reconciliation_issue",
            "provider_snapshot", "created_by", "created_at", "updated_at",
        )
        read_only_fields = fields


class ReceivableSerializer(serializers.ModelSerializer):
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all(), required=False, allow_null=True)
    store = serializers.PrimaryKeyRelatedField(queryset=Store.objects.filter(active=True), required=False, allow_null=True)
    account = serializers.PrimaryKeyRelatedField(queryset=ChartOfAccount.objects.filter(active=True),
                                                 required=False, allow_null=True)
    account_code = serializers.CharField(source="account.code", read_only=True, allow_null=True)
    account_name = serializers.CharField(source="account.name", read_only=True, allow_null=True)
    cost_center = serializers.PrimaryKeyRelatedField(queryset=CostCenter.objects.filter(active=True),
                                                     required=False, allow_null=True)
    cost_center_name = serializers.CharField(source="cost_center.name", read_only=True, allow_null=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))

    class Meta:
        model = Receivable
        fields = ("id", "customer", "store", "account", "account_code", "account_name", "cost_center",
                  "cost_center_name", "reference", "amount", "credited_amount", "balance",
                  "due_date", "status", "paid_at", "payment_date", "paid_by", "settled_amount", "settlement_method",
                  "settlement_reference", "created_at")
        read_only_fields = ("id", "credited_amount", "balance", "status", "created_at", "paid_at",
                            "payment_date", "paid_by", "settled_amount", "settlement_method",
                            "settlement_reference")

    def validate_reference(self, value):
        value = value.strip().upper()
        if not value:
            raise serializers.ValidationError("Informe a referência do recebível.")
        return value

    def validate(self, attrs):
        if self.instance is None:
            missing = [field for field in ("customer", "store", "account", "amount", "due_date", "reference")
                       if not attrs.get(field)]
            if missing:
                raise serializers.ValidationError({field: "Este campo é obrigatório para um lançamento manual." 
                                                   for field in missing})
        return attrs


class PayableSerializer(serializers.ModelSerializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all())
    store = serializers.PrimaryKeyRelatedField(queryset=Store.objects.filter(active=True), required=False, allow_null=True)
    account = serializers.PrimaryKeyRelatedField(queryset=ChartOfAccount.objects.filter(active=True), required=False, allow_null=True)
    account_code = serializers.CharField(source="account.code", read_only=True, allow_null=True)
    account_name = serializers.CharField(source="account.name", read_only=True, allow_null=True)
    cost_center = serializers.PrimaryKeyRelatedField(queryset=CostCenter.objects.filter(active=True), required=False, allow_null=True)
    cost_center_name = serializers.CharField(source="cost_center.name", read_only=True, allow_null=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))

    class Meta:
        model = Payable
        fields = ("id", "supplier", "store", "account", "account_code", "account_name", "cost_center",
                  "cost_center_name", "reference", "amount", "due_date", "competence_date", "status", "paid_at", "payment_date",
                  "settled_amount", "settlement_method", "settlement_reference", "paid_by", "created_at")
        read_only_fields = ("id", "created_at", "paid_at", "payment_date", "paid_by", "settled_amount",
                            "settlement_method", "settlement_reference", "status")

    def validate_reference(self, value):
        value = value.strip().upper()
        if not value:
            raise serializers.ValidationError("Informe a referência da conta a pagar.")
        return value

    def validate(self, attrs):
        if self.instance is None:
            missing = [field for field in ("supplier", "store", "account", "amount", "due_date", "competence_date", "reference")
                       if not attrs.get(field)]
            if missing:
                raise serializers.ValidationError({field: "Este campo é obrigatório para um lançamento manual."
                                                   for field in missing})
        return attrs
