import uuid
from django.db.models import Q

from django.db import models

from erp_varejo.modules.catalog.models import Product
from erp_varejo.modules.customers.models import Customer
from erp_varejo.modules.inventory.models import Store


class Sale(models.Model):
    class Channel(models.TextChoices):
        POS = "POS", "Loja física / PDV"
        ECOMMERCE = "ECOMMERCE", "E-commerce"
        MARKETPLACE = "MARKETPLACE", "Marketplace"
        APP = "APP", "Aplicativo"
        SOCIAL = "SOCIAL", "Social commerce"
        OTHER = "OTHER", "Outro"

    class Status(models.TextChoices):
        COMPLETED = "COMPLETED", "Concluída"
        CANCELLED = "CANCELLED", "Cancelada"

    reference = models.CharField(max_length=55, unique=True)
    channel = models.CharField(max_length=16, choices=Channel.choices, default=Channel.POS)
    external_reference = models.CharField(max_length=100, blank=True)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="sales")
    cash_session = models.ForeignKey("sales.CashSession", null=True, blank=True,
                                     on_delete=models.PROTECT, related_name="sales")
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT, related_name="sales")
    created_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="created_sales")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.COMPLETED)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cancellation_reason = models.CharField(max_length=240, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    canceled_by = models.ForeignKey("auth.User", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="cancelled_sales")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("checkout_sale", "Can complete a sale at checkout"),
            ("cancel_sale", "Can cancel a sale"),
            ("return_sale", "Can register a sale return"),
        ]


class CashRegister(models.Model):
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="cash_registers")
    code = models.CharField(max_length=24)
    name = models.CharField(max_length=80)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("store_id", "code")
        constraints = [models.UniqueConstraint(fields=("store", "code"), name="uniq_cash_register_code_per_store")]
        permissions = [("manage_cashregister", "Can manage store cash registers")]


class CashSession(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Aberto"
        CLOSED = "CLOSED", "Fechado"

    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="cash_sessions")
    cash_register = models.ForeignKey(CashRegister, on_delete=models.PROTECT, related_name="sessions")
    opened_by = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL, related_name="opened_cash_sessions")
    opened_at = models.DateTimeField(auto_now_add=True)
    opening_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    closed_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="closed_cash_sessions")
    closed_at = models.DateTimeField(null=True, blank=True)
    expected_cash = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    counted_cash = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    variance = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    closing_notes = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ("-opened_at",)
        permissions = [
            ("open_cashsession", "Can open a cash session"),
            ("close_cashsession", "Can close a cash session"),
        ]
        constraints = [models.UniqueConstraint(fields=("cash_register",), condition=models.Q(status="OPEN"),
                                                name="uniq_open_session_per_register")]


class SalesOrder(models.Model):
    class Fulfillment(models.TextChoices):
        PICKUP = "PICKUP", "Retirada na loja"
        DELIVERY = "DELIVERY", "Entrega"

    class Status(models.TextChoices):
        NEW = "NEW", "Novo"
        RESERVED = "RESERVED", "Estoque reservado"
        PREPARING = "PREPARING", "Em separação"
        READY_FOR_PICKUP = "READY_FOR_PICKUP", "Pronto para retirada"
        OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY", "Saiu para entrega"
        COMPLETED = "COMPLETED", "Concluído"
        CANCELLED = "CANCELLED", "Cancelado"
        EXPIRED = "EXPIRED", "Reserva expirada"

    class PaymentStatus(models.TextChoices):
        PENDING = "PENDING", "Pendente"
        PAID = "PAID", "Pago"
        FAILED = "FAILED", "Falhou"
        REFUNDED = "REFUNDED", "Reembolsado"

    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="sales_orders")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="sales_orders")
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT, related_name="sales_orders")
    channel = models.CharField(max_length=16, choices=Sale.Channel.choices)
    external_reference = models.CharField(max_length=100)
    fulfillment = models.CharField(max_length=10, choices=Fulfillment.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    payment_status = models.CharField(max_length=10, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    payment_method = models.CharField(max_length=16, choices=(
        ("CASH", "Dinheiro"), ("PIX", "PIX"), ("DEBIT_CARD", "Cartão de débito"),
        ("CREDIT_CARD", "Cartão de crédito"), ("VOUCHER", "Vale"),
        ("ON_ACCOUNT", "A prazo"), ("OTHER", "Outro"),
    ), blank=True)
    delivery_address = models.JSONField(default=dict, blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    reservation_expires_at = models.DateTimeField(null=True, blank=True)
    sale = models.OneToOneField(Sale, null=True, blank=True, on_delete=models.PROTECT, related_name="source_order")
    created_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="created_sales_orders")
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("workspace", "channel", "external_reference"), name="uniq_order_external_reference"),
        ]
        permissions = [
            ("reserve_salesorder", "Can reserve stock for an order"),
            ("prepare_salesorder", "Can prepare an order"),
            ("fulfill_salesorder", "Can fulfill an order"),
            ("complete_salesorder", "Can complete an order"),
            ("cancel_salesorder", "Can cancel an order"),
            ("record_salesorderpayment", "Can record channel payment confirmations"),
        ]


class SalesOrderItem(models.Model):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sales_order_items")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    @property
    def line_total(self):
        return self.quantity * self.unit_price - self.discount


class SalesOrderEvent(models.Model):
    class Kind(models.TextChoices):
        STATUS = "STATUS", "Mudança de situação"
        PAYMENT = "PAYMENT", "Mudança de pagamento"

    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    status = models.CharField(max_length=20, blank=True)
    payment_status = models.CharField(max_length=10, blank=True)
    note = models.CharField(max_length=240, blank=True)
    actor = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="sales_order_events")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")


class StockReservation(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Ativa"
        CONSUMED = "CONSUMED", "Consumida"
        RELEASED = "RELEASED", "Liberada"
        EXPIRED = "EXPIRED", "Expirada"

    order_item = models.ForeignKey(SalesOrderItem, on_delete=models.PROTECT, related_name="reservations")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="stock_reservations")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_reservations")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="order_reservation_quantity_positive"),
            models.UniqueConstraint(fields=("order_item",), condition=Q(status="ACTIVE"),
                                    name="uniq_active_reservation_per_order_item"),
        ]


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    unit_cost_snapshot = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def save(self, *args, **kwargs):
        if self._state.adding and self.unit_cost_snapshot is None:
            self.unit_cost_snapshot = Product.objects.filter(pk=self.product_id).values_list(
                "cost_price", flat=True,
            ).first()
        super().save(*args, **kwargs)

    @property
    def line_total(self):
        from decimal import Decimal, ROUND_HALF_UP

        return (self.quantity * self.unit_price - self.discount).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def cost_total(self):
        if self.unit_cost_snapshot is None:
            return None
        from decimal import Decimal, ROUND_HALF_UP

        return (self.quantity * self.unit_cost_snapshot).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)


class SalePayment(models.Model):
    class Gateway(models.TextChoices):
        MERCADO_PAGO = "MERCADO_PAGO", "Mercado Pago"

    class Method(models.TextChoices):
        CASH = "CASH", "Dinheiro"
        PIX = "PIX", "PIX"
        DEBIT_CARD = "DEBIT_CARD", "Cartão de débito"
        CREDIT_CARD = "CREDIT_CARD", "Cartão de crédito"
        VOUCHER = "VOUCHER", "Vale"
        ON_ACCOUNT = "ON_ACCOUNT", "A prazo"
        OTHER = "OTHER", "Outro"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendente"
        RECEIVED = "RECEIVED", "Recebido"
        CANCELLED = "CANCELLED", "Cancelado"

    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="payments")
    method = models.CharField(max_length=16, choices=Method.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RECEIVED)
    receivable = models.OneToOneField("finance.Receivable", null=True, blank=True,
                                      on_delete=models.PROTECT, related_name="sale_payment")
    gateway_provider = models.CharField(max_length=20, choices=Gateway.choices, blank=True)
    gateway_order_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    gateway_payment_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def effective_status(self):
        if self.receivable_id:
            if self.receivable.status == "PAID":
                return self.Status.RECEIVED
            if self.receivable.status == "CANCELLED":
                return self.Status.CANCELLED
            if self.receivable.status == "CREDITED":
                return self.Status.CANCELLED
        return self.status

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0),
                                              name="sale_payment_amount_positive")]


class SaleRefund(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendente"
        PROCESSING = "PROCESSING", "Enviado ao gateway"
        FAILED = "FAILED", "Falha no gateway"
        REFUNDED = "REFUNDED", "Reembolsado"

    payment = models.ForeignKey(SalePayment, on_delete=models.PROTECT, related_name="refunds")
    gateway_attempt = models.ForeignKey("finance.MercadoPagoAttempt", null=True, blank=True,
                                        on_delete=models.PROTECT, related_name="sale_refunds")
    sale_return = models.ForeignKey("sales.SaleReturn", null=True, blank=True,
                                    on_delete=models.PROTECT, related_name="refunds")
    cash_session = models.ForeignKey("sales.CashSession", null=True, blank=True,
                                     on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=240)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    requested_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="requested_sale_refunds")
    processed_by = models.ForeignKey("auth.User", null=True, blank=True,
                                     on_delete=models.PROTECT, related_name="processed_sale_refunds")
    gateway_order_id = models.CharField(max_length=80, blank=True)
    gateway_payment_id = models.CharField(max_length=80, blank=True)
    gateway_refund_id = models.CharField(max_length=80, blank=True, db_index=True)
    gateway_status = models.CharField(max_length=40, blank=True)
    gateway_idempotency_key = models.UUIDField(default=uuid.uuid4, editable=False)
    gateway_attempt_count = models.PositiveSmallIntegerField(default=0)
    gateway_last_attempt_at = models.DateTimeField(null=True, blank=True)
    gateway_error = models.CharField(max_length=240, blank=True)
    gateway_overpayment = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0),
                                              name="sale_refund_amount_positive"),
                       models.UniqueConstraint(fields=("gateway_attempt", "gateway_overpayment"),
                                               condition=models.Q(gateway_overpayment=True),
                                               name="uniq_auto_refund_per_mp_attempt")]
        permissions = [
            ("confirm_salerefund", "Can confirm a completed sale refund"),
            ("process_gatewayrefund", "Can process a refund in the payment gateway"),
        ]


class SaleReturn(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    reference = models.CharField(max_length=80, unique=True)
    reason = models.CharField(max_length=240)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    credited_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_by = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL,
                                   related_name="created_sale_returns")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(total_amount__gte=0), name="sale_return_total_nonnegative"),
            models.CheckConstraint(condition=models.Q(credited_amount__gte=0), name="sale_return_credit_nonnegative"),
            models.CheckConstraint(condition=models.Q(refund_amount__gte=0), name="sale_return_refund_nonnegative"),
        ]


class SaleReturnItem(models.Model):
    sale_return = models.ForeignKey(SaleReturn, on_delete=models.CASCADE, related_name="items")
    sale_item = models.ForeignKey(SaleItem, on_delete=models.PROTECT, related_name="returns")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("sale_return", "sale_item"), name="uniq_return_item_per_return"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="return_item_quantity_positive"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="return_item_amount_nonnegative"),
        ]
