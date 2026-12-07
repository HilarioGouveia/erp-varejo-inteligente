from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models


cnpj_digits = RegexValidator(r"^\d{14}$", "CNPJ deve conter exatamente 14 dígitos.")
municipality_digits = RegexValidator(r"^\d{7}$", "Código IBGE deve conter exatamente 7 dígitos.")
postal_digits = RegexValidator(r"^\d{8}$", "CEP deve conter exatamente 8 dígitos.")
ncm_digits = RegexValidator(r"^\d{8}$", "NCM deve conter exatamente 8 dígitos.")
cest_digits = RegexValidator(r"^\d{7}$", "CEST deve conter exatamente 7 dígitos.")
cfop_digits = RegexValidator(r"^\d{4}$", "CFOP deve conter exatamente 4 dígitos.")
icms_digits = RegexValidator(r"^\d{2,3}$", "Informe um CST de 2 dígitos ou CSOSN de 3 dígitos.")
tax_situation_digits = RegexValidator(r"^\d{2}$", "O código deve conter exatamente 2 dígitos.")
payment_code_digits = RegexValidator(r"^\d{2}$", "O código fiscal de pagamento deve conter 2 dígitos.")


class FiscalIssuerProfile(models.Model):
    class TaxRegime(models.TextChoices):
        SIMPLES = "1", "Simples Nacional"
        SIMPLES_EXCESS = "2", "Simples Nacional, excesso de sublimite"
        NORMAL = "3", "Regime normal"
        MEI = "4", "MEI"

    store = models.OneToOneField("inventory.Store", on_delete=models.PROTECT, related_name="fiscal_profile")
    legal_name = models.CharField(max_length=180, blank=True)
    trade_name = models.CharField(max_length=180, blank=True)
    cnpj = models.CharField(max_length=14, blank=True, validators=[cnpj_digits])
    state_registration = models.CharField(max_length=20, blank=True)
    tax_regime = models.CharField(max_length=1, choices=TaxRegime.choices, blank=True)
    paf_authorization_reference = models.CharField(max_length=120, blank=True,
        help_text="Referência da autorização de uso do PAF-NFC-e e vínculo do estabelecimento no SAT/SEF-SC. Não informe senhas.")
    street = models.CharField(max_length=120, blank=True)
    number = models.CharField(max_length=20, blank=True)
    complement = models.CharField(max_length=80, blank=True)
    neighborhood = models.CharField(max_length=80, blank=True)
    city = models.CharField(max_length=80, blank=True)
    municipality_code = models.CharField(max_length=7, blank=True, validators=[municipality_digits])
    state = models.CharField(max_length=2, default="SC", choices=(("SC", "Santa Catarina"),))
    postal_code = models.CharField(max_length=8, blank=True, validators=[postal_digits])
    phone = models.CharField(max_length=20, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.store.code} — {self.legal_name or 'Emitente fiscal'}"


class FiscalNfceConfig(models.Model):
    class Environment(models.TextChoices):
        HOMOLOGATION = "HOMOLOGATION", "Homologação"
        PRODUCTION = "PRODUCTION", "Produção"

    issuer = models.ForeignKey(FiscalIssuerProfile, on_delete=models.PROTECT, related_name="nfce_configs")
    environment = models.CharField(max_length=16, choices=Environment.choices)
    series = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(999)])
    next_number = models.PositiveBigIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(999999999)])
    csc_id = models.CharField(max_length=16, blank=True)
    csc_secret_ref = models.CharField(max_length=240, blank=True,
                                     help_text="Referência no secret manager; nunca grave o CSC aqui.")
    certificate_secret_ref = models.CharField(max_length=240, blank=True,
                                              help_text="Referência do certificado A1 no secret manager.")
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("issuer", "environment"), name="uniq_nfce_config_env")]
        ordering = ("issuer__store__code", "environment")

    def clean(self):
        if self.environment != self.Environment.HOMOLOGATION:
            raise ValidationError({"environment": "Esta fase aceita somente configuração de homologação."})

    def __str__(self):
        return f"{self.issuer.store.code} — NFC-e {self.get_environment_display()}"


class ProductFiscalData(models.Model):
    class Origin(models.TextChoices):
        NATIONAL = "0", "Nacional"
        IMPORTED_DIRECT = "1", "Estrangeira — importação direta"
        IMPORTED_DOMESTIC = "2", "Estrangeira — adquirida no mercado interno"
        NATIONAL_IMPORT_CONTENT_OVER_40 = "3", "Nacional — conteúdo de importação acima de 40%"
        NATIONAL_PROCESSES_BASIC = "4", "Nacional — processo produtivo básico"
        NATIONAL_IMPORT_CONTENT_UNDER_EQUAL_40 = "5", "Nacional — conteúdo de importação até 40%"
        IMPORTED_NO_SIMILAR = "6", "Estrangeira — sem similar nacional"
        IMPORTED_DOMESTIC_OVER_70 = "7", "Estrangeira — adquirida no mercado interno, importação acima de 70%"
        NATIONAL_IMPORT_CONTENT_OVER_70 = "8", "Nacional — conteúdo de importação acima de 70%"
    product = models.OneToOneField("catalog.Product", on_delete=models.PROTECT, related_name="fiscal_data")
    ncm = models.CharField(max_length=8, blank=True, validators=[ncm_digits])
    cest = models.CharField(max_length=7, blank=True, validators=[cest_digits])
    origin = models.CharField(max_length=1, choices=Origin.choices, blank=True)
    commercial_unit = models.CharField(max_length=6, blank=True)
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.product.sku} — dados fiscais"


class FiscalTaxRule(models.Model):
    class Operation(models.TextChoices):
        SALE = "SALE", "Venda interna ao consumidor"
        RETURN = "RETURN", "Devolução de venda"

    issuer = models.ForeignKey(FiscalIssuerProfile, on_delete=models.PROTECT, related_name="tax_rules")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="fiscal_tax_rules")
    operation = models.CharField(max_length=8, choices=Operation.choices, default=Operation.SALE)
    cfop = models.CharField(max_length=4, blank=True, validators=[cfop_digits])
    icms_code = models.CharField(max_length=3, blank=True,
                                 validators=[icms_digits],
                                 help_text="CST ou CSOSN conforme regime e validação contábil.")
    icms_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True,
                                    validators=[MinValueValidator(0), MaxValueValidator(100)])
    pis_code = models.CharField(max_length=2, blank=True, validators=[tax_situation_digits])
    pis_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True,
                                   validators=[MinValueValidator(0), MaxValueValidator(100)])
    cofins_code = models.CharField(max_length=2, blank=True, validators=[tax_situation_digits])
    cofins_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True,
                                       validators=[MinValueValidator(0), MaxValueValidator(100)])
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("issuer", "product", "operation"),
                                                name="uniq_issuer_product_tax_operation")]

    def clean(self):
        if self.issuer_id and self.product_id and self.issuer.store.workspace_id != self.product.workspace_id:
            raise ValidationError({"product": "O produto e o emitente devem pertencer ao mesmo workspace."})


class FiscalPaymentMapping(models.Model):
    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Dinheiro"
        PIX = "PIX", "PIX"
        DEBIT_CARD = "DEBIT_CARD", "Cartão de débito"
        CREDIT_CARD = "CREDIT_CARD", "Cartão de crédito"
        VOUCHER = "VOUCHER", "Vale"
        ON_ACCOUNT = "ON_ACCOUNT", "A prazo"
        OTHER = "OTHER", "Outro"

    issuer = models.ForeignKey(FiscalIssuerProfile, on_delete=models.PROTECT, related_name="payment_mappings")
    payment_method = models.CharField(max_length=16, choices=PaymentMethod.choices)
    sefaz_code = models.CharField(max_length=2, validators=[payment_code_digits],
                                  help_text="Código tPag conforme tabela vigente validada pelo responsável fiscal.")
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("issuer", "payment_method"),
                                                name="uniq_issuer_payment_mapping")]
        ordering = ("issuer__store__code", "payment_method")

    def __str__(self):
        return f"{self.issuer.store.code} — {self.get_payment_method_display()} → {self.sefaz_code}"


class FiscalDocument(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Rascunho — dados pendentes"
        READY = "READY", "Preparada para homologação"
        SUBMITTING = "SUBMITTING", "Envio em andamento"
        AUTHORIZED = "AUTHORIZED", "Autorizada pela SEFAZ"
        REJECTED = "REJECTED", "Rejeitada pela SEFAZ"
        CANCELLATION_PENDING = "CANCELLATION_PENDING", "Cancelamento pendente"
        CANCELLED = "CANCELLED", "Cancelada pela SEFAZ"

    class Environment(models.TextChoices):
        HOMOLOGATION = "HOMOLOGATION", "Homologação"
        PRODUCTION = "PRODUCTION", "Produção"

    sale = models.OneToOneField("sales.Sale", on_delete=models.PROTECT, related_name="fiscal_document")
    store = models.ForeignKey("inventory.Store", on_delete=models.PROTECT, related_name="fiscal_documents")
    issuer = models.ForeignKey(FiscalIssuerProfile, null=True, blank=True, on_delete=models.PROTECT,
                               related_name="documents")
    config = models.ForeignKey(FiscalNfceConfig, null=True, blank=True, on_delete=models.PROTECT,
                              related_name="documents")
    environment = models.CharField(max_length=16, choices=Environment.choices, default=Environment.HOMOLOGATION)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.DRAFT)
    validation_issues = models.JSONField(default=list, blank=True)
    issuer_snapshot = models.JSONField(default=dict, blank=True)
    config_snapshot = models.JSONField(default=dict, blank=True)
    number = models.PositiveBigIntegerField(null=True, blank=True)
    series = models.PositiveSmallIntegerField(null=True, blank=True)
    access_key = models.CharField(max_length=44, blank=True, db_index=True)
    protocol = models.CharField(max_length=40, blank=True)
    xml = models.TextField(blank=True)
    sefaz_response = models.JSONField(default=dict, blank=True)
    qr_code_url = models.URLField(max_length=1000, blank=True)
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="prepared_fiscal_documents")
    prepared_at = models.DateTimeField(null=True, blank=True)
    authorized_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        permissions = [
            ("prepare_fiscaldocument", "Can prepare an NFC-e from a sale"),
            ("submit_fiscaldocument", "Can submit an NFC-e to SEFAZ"),
            ("cancel_fiscaldocument", "Can cancel an authorized NFC-e"),
        ]

    def __str__(self):
        return f"NFC-e para {self.sale.reference} — {self.get_status_display()}"


class FiscalDocumentLine(models.Model):
    document = models.ForeignKey(FiscalDocument, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.SET_NULL)
    sku = models.CharField(max_length=64)
    description = models.CharField(max_length=180)
    ncm = models.CharField(max_length=8, blank=True)
    cest = models.CharField(max_length=7, blank=True)
    origin = models.CharField(max_length=1, blank=True)
    cfop = models.CharField(max_length=4, blank=True)
    icms_code = models.CharField(max_length=3, blank=True)
    icms_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    pis_code = models.CharField(max_length=2, blank=True)
    pis_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    cofins_code = models.CharField(max_length=2, blank=True)
    cofins_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit = models.CharField(max_length=12)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=12, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)


class FiscalDocumentPayment(models.Model):
    document = models.ForeignKey(FiscalDocument, on_delete=models.CASCADE, related_name="payments")
    method = models.CharField(max_length=16)
    sefaz_code = models.CharField(max_length=2, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
