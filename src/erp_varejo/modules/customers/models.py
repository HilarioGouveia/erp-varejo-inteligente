import re
import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from erp_varejo.modules.workspaces.models import Workspace


class ImmutableLedgerQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("O ledger de fidelidade é imutável.")

    def delete(self):
        raise ValidationError("O ledger de fidelidade é imutável.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("O ledger de fidelidade é imutável.")

    def bulk_create(self, objs, **kwargs):
        raise ValidationError("Use o fluxo de aplicação para criar lançamentos do ledger.")


class ImmutableLedgerManager(models.Manager.from_queryset(ImmutableLedgerQuerySet)):
    pass


def normalize_document(value):
    value = (value or "").strip().upper()
    if value and re.fullmatch(r"[0-9.\-/\s]+", value):
        return re.sub(r"\D", "", value)
    return value


class Customer(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="customers")
    name = models.CharField(max_length=180)
    document = models.CharField(max_length=20, blank=True, db_index=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    birth_date = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    anonymized_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(
            fields=("workspace", "document"), condition=~Q(document=""),
            name="uniq_customer_document_workspace",
        )]

    def save(self, *args, **kwargs):
        self.document = normalize_document(self.document)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class CustomerAddress(models.Model):
    class AddressType(models.TextChoices):
        HOME = "HOME", "Residencial"
        WORK = "WORK", "Comercial"
        DELIVERY = "DELIVERY", "Entrega"
        BILLING = "BILLING", "Cobrança"
        OTHER = "OTHER", "Outro"

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="addresses")
    address_type = models.CharField(max_length=10, choices=AddressType.choices, default=AddressType.HOME)
    label = models.CharField(max_length=60, blank=True)
    street = models.CharField(max_length=180)
    number = models.CharField(max_length=20, blank=True)
    complement = models.CharField(max_length=100, blank=True)
    neighborhood = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2, blank=True)
    postal_code = models.CharField(max_length=8, blank=True)
    country = models.CharField(max_length=2, default="BR")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-is_default", "id")
        constraints = [models.UniqueConstraint(
            fields=("customer",), condition=Q(is_default=True), name="uniq_default_customer_address",
        )]

    def __str__(self):
        return f"{self.street}, {self.number} — {self.city}"


class CustomerConsent(models.Model):
    class Purpose(models.TextChoices):
        MARKETING = "MARKETING", "Comunicações de marketing"
        PERSONALIZED_OFFERS = "PERSONALIZED_OFFERS", "Ofertas personalizadas"

    class Channel(models.TextChoices):
        EMAIL = "EMAIL", "E-mail"
        SMS = "SMS", "SMS"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        PHONE = "PHONE", "Telefone"

    class Decision(models.TextChoices):
        GRANTED = "GRANTED", "Consentiu"
        REVOKED = "REVOKED", "Revogou"

    class Source(models.TextChoices):
        POS = "POS", "Ponto de venda"
        CUSTOMER_SERVICE = "CUSTOMER_SERVICE", "Atendimento"
        CUSTOMER_PORTAL = "CUSTOMER_PORTAL", "Portal do cliente"
        IMPORT = "IMPORT", "Importação auditada"
        OTHER = "OTHER", "Outro"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="consent_events")
    purpose = models.CharField(max_length=24, choices=Purpose.choices)
    channel = models.CharField(max_length=12, choices=Channel.choices)
    decision = models.CharField(max_length=8, choices=Decision.choices)
    source = models.CharField(max_length=20, choices=Source.choices)
    policy_version = models.CharField(max_length=40, blank=True)
    evidence_reference = models.CharField(max_length=120, blank=True,
                                          help_text="Referência externa da evidência; não armazene o documento aqui.")
    recorded_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-recorded_at", "-id")
        indexes = [models.Index(fields=("customer", "purpose", "channel", "recorded_at"))]

    def clean(self):
        if self.decision == self.Decision.GRANTED and not self.policy_version:
            raise ValidationError({"policy_version": "Informe a versão do texto de consentimento apresentado."})

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Eventos de consentimento são imutáveis; registre uma nova decisão.")
        self.full_clean()
        super().save(*args, **kwargs)


class CustomerPrivacyRequest(models.Model):
    class Kind(models.TextChoices):
        ACCESS = "ACCESS", "Confirmação ou acesso"
        CORRECTION = "CORRECTION", "Correção de dados"
        ANONYMIZATION = "ANONYMIZATION", "Anonimização ou eliminação"
        PORTABILITY = "PORTABILITY", "Portabilidade"
        SHARING_INFORMATION = "SHARING_INFORMATION", "Informação sobre compartilhamento"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Aberta"
        IN_REVIEW = "IN_REVIEW", "Em análise"
        APPROVED = "APPROVED", "Aprovada"
        COMPLETED = "COMPLETED", "Concluída"
        DENIED = "DENIED", "Não atendida"

    class Channel(models.TextChoices):
        IN_PERSON = "IN_PERSON", "Presencial"
        PHONE = "PHONE", "Telefone"
        EMAIL = "EMAIL", "E-mail"
        OTHER = "OTHER", "Outro"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="privacy_requests")
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    recorded_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="recorded_customer_privacy_requests")
    approved_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="approved_customer_privacy_requests")
    resolved_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="resolved_customer_privacy_requests")
    requested_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-requested_at",)
        permissions = [
            ("approve_customerprivacyrequest", "Can approve customer privacy requests"),
            ("anonymize_customer", "Can anonymize customer personal data"),
        ]


class LoyaltyProgram(models.Model):
    """Workspace-scoped earning policy; disabled until configured by the business."""

    workspace = models.OneToOneField(Workspace, on_delete=models.PROTECT, related_name="loyalty_program")
    enabled = models.BooleanField(default=False)
    points_per_currency = models.DecimalField(max_digits=8, decimal_places=4, default=1)
    minimum_sale_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(points_per_currency__gt=0), name="loyalty_rate_positive"),
            models.CheckConstraint(condition=Q(minimum_sale_amount__gte=0), name="loyalty_min_sale_nonnegative"),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).values(
                "enabled", "points_per_currency", "minimum_sale_amount", "version",
            ).first()
            if previous and any(previous[name] != getattr(self, name) for name in (
                "enabled", "points_per_currency", "minimum_sale_amount",
            )):
                self.version = previous["version"] + 1
        super().save(*args, **kwargs)


class LoyaltyEntry(models.Model):
    class Kind(models.TextChoices):
        EARN = "EARN", "Crédito por venda"
        RETURN_REVERSAL = "RETURN_REVERSAL", "Estorno por devolução"
        CANCEL_REVERSAL = "CANCEL_REVERSAL", "Estorno por cancelamento"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="loyalty_entries")
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="loyalty_entries")
    sale = models.ForeignKey("sales.Sale", on_delete=models.PROTECT, related_name="loyalty_entries")
    sale_return = models.ForeignKey("sales.SaleReturn", null=True, blank=True,
                                    on_delete=models.PROTECT, related_name="loyalty_entries")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    points = models.BigIntegerField()
    calculation_basis_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    points_per_currency = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    minimum_sale_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    source_reference = models.CharField(max_length=100)
    idempotency_key = models.CharField(max_length=120, unique=True)
    program_version = models.PositiveIntegerField()
    description = models.CharField(max_length=240)
    recorded_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    objects = ImmutableLedgerManager()

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=("customer", "created_at"))]
        constraints = [models.CheckConstraint(condition=~Q(points=0), name="loyalty_entry_nonzero")]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Lançamentos de fidelidade são imutáveis; registre um novo lançamento de ajuste.")
        if (self.sale.store.workspace_id != self.workspace_id
                or self.customer.workspace_id != self.workspace_id):
            raise ValidationError("Cliente, venda e lançamento devem pertencer ao mesmo workspace.")
        if self.sale.customer_id != self.customer_id:
            raise ValidationError("A venda de origem deve pertencer ao mesmo cliente do lançamento.")
        if self.sale_return_id and self.sale_return.sale_id != self.sale_id:
            raise ValidationError("A devolução de origem deve pertencer à venda do lançamento.")
        if self.kind == self.Kind.EARN and self.points < 0:
            raise ValidationError({"points": "Créditos de venda devem ser positivos."})
        if self.kind != self.Kind.EARN and self.points > 0:
            raise ValidationError({"points": "Estornos devem ser negativos."})
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("O ledger de fidelidade é imutável; não remova lançamentos.")
