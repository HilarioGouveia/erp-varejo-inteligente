import logging
import re

from django.db import transaction
from django.utils import timezone

from erp_varejo.config.observability import current_request_id
from erp_varejo.modules.catalog.models import Product
from erp_varejo.modules.sales.models import Sale, SalePayment

from .models import (
    FiscalDocument,
    FiscalDocumentLine,
    FiscalDocumentPayment,
    FiscalIssuerProfile,
    FiscalNfceConfig,
    FiscalPaymentMapping,
    FiscalTaxRule,
    ProductFiscalData,
)


logger = logging.getLogger("erp_varejo.modules.fiscal")


class FiscalRuleViolation(Exception):
    pass


ISSUER_REQUIRED_FIELDS = (
    "legal_name", "cnpj", "state_registration", "tax_regime", "paf_authorization_reference",
    "street", "number", "neighborhood", "city", "municipality_code", "state", "postal_code",
)


def _issuer_snapshot(issuer):
    if not issuer:
        return {}
    return {
        field: getattr(issuer, field)
        for field in (
            "legal_name", "trade_name", "cnpj", "state_registration", "tax_regime", "street", "number",
            "complement", "neighborhood", "city", "municipality_code", "state", "postal_code", "phone",
        )
    }


def _configuration_issues(issuer, config, *, products=(), payment_methods=()):
    issues = []
    if not issuer:
        issues.append("Cadastre o perfil fiscal do emitente da loja.")
    else:
        if not issuer.active:
            issues.append("O perfil fiscal do emitente está inativo.")
        missing = [field for field in ISSUER_REQUIRED_FIELDS if not getattr(issuer, field)]
        if missing:
            issues.append("Preencha os campos do emitente: " + ", ".join(missing) + ".")
        if issuer.state != "SC":
            issues.append("Este fluxo inicial está preparado apenas para estabelecimentos de Santa Catarina.")
        if len(issuer.cnpj) != 14 or not issuer.cnpj.isdigit():
            issues.append("CNPJ deve conter 14 dígitos.")
        if len(issuer.municipality_code) != 7 or not issuer.municipality_code.isdigit():
            issues.append("Código IBGE do município deve conter 7 dígitos.")
        if len(issuer.postal_code) != 8 or not issuer.postal_code.isdigit():
            issues.append("CEP deve conter 8 dígitos.")
    if not config:
        issues.append("Cadastre a configuração NFC-e de homologação da loja.")
    elif not config.active:
        issues.append("A configuração NFC-e de homologação está inativa.")
    else:
        if config.environment != FiscalNfceConfig.Environment.HOMOLOGATION:
            issues.append("A preparação deste fluxo só aceita configuração de homologação.")
        for field, label in (
            ("csc_id", "ID do CSC de homologação"),
            ("csc_secret_ref", "referência do segredo CSC no secret manager"),
            ("certificate_secret_ref", "referência do certificado A1 no secret manager"),
        ):
            if not getattr(config, field):
                issues.append(f"Informe {label}.")
    product_rows = list(products)
    if product_rows:
        fiscal_data = {
            row.product_id: row
            for row in ProductFiscalData.objects.filter(product__in=product_rows, active=True)
        }
        rules = {
            row.product_id: row for row in FiscalTaxRule.objects.filter(
                issuer_id=issuer.pk if issuer else None, product__in=product_rows,
                operation=FiscalTaxRule.Operation.SALE, active=True,
            )
        }
        for product in product_rows:
            data = fiscal_data.get(product.pk)
            rule = rules.get(product.pk)
            if not data:
                issues.append(f"Produto {product.sku}: cadastre dados fiscais ativos (NCM, origem e unidade).")
            else:
                if not re.fullmatch(r"\d{8}", data.ncm or ""):
                    issues.append(f"Produto {product.sku}: NCM deve conter 8 dígitos.")
                if data.cest and not re.fullmatch(r"\d{7}", data.cest):
                    issues.append(f"Produto {product.sku}: CEST deve conter 7 dígitos.")
                if data.origin not in ProductFiscalData.Origin.values:
                    issues.append(f"Produto {product.sku}: informe uma origem fiscal válida.")
                if not (data.commercial_unit or product.unit):
                    issues.append(f"Produto {product.sku}: informe a unidade comercial.")
            if not rule:
                issues.append(f"Produto {product.sku}: cadastre regra fiscal de venda para o emitente.")
            else:
                if not re.fullmatch(r"\d{4}", rule.cfop or ""):
                    issues.append(f"Produto {product.sku}: CFOP deve conter 4 dígitos.")
                if not re.fullmatch(r"\d{2,3}", rule.icms_code or ""):
                    issues.append(f"Produto {product.sku}: informe CST ou CSOSN com formato válido.")
                if not re.fullmatch(r"\d{2}", rule.pis_code or ""):
                    issues.append(f"Produto {product.sku}: informe o código de situação tributária do PIS.")
                if not re.fullmatch(r"\d{2}", rule.cofins_code or ""):
                    issues.append(f"Produto {product.sku}: informe o código de situação tributária do COFINS.")

    methods = set(payment_methods)
    if methods:
        mapped_methods = set(FiscalPaymentMapping.objects.filter(
            issuer_id=issuer.pk if issuer else None, active=True, payment_method__in=methods,
        ).values_list("payment_method", flat=True))
        for method in sorted(methods - mapped_methods):
            issues.append(f"Forma de pagamento {method}: configure o código tPag validado pelo responsável fiscal.")
    return issues


def get_nfce_readiness(store):
    issuer = FiscalIssuerProfile.objects.filter(store=store).first()
    config = FiscalNfceConfig.objects.filter(
        issuer=issuer, environment=FiscalNfceConfig.Environment.HOMOLOGATION,
    ).first() if issuer else None
    stocked_products = Product.objects.filter(
        active=True, workspace=store.workspace, stock_balances__store=store,
    ).distinct()
    issues = _configuration_issues(
        issuer, config, products=stocked_products,
        payment_methods=SalePayment.Method.values,
    )
    logger.info(
        "nfce_readiness request_id=%s store_id=%s ready=%s issue_count=%s product_count=%s",
        current_request_id(), store.pk, not issues, len(issues), stocked_products.count(),
    )
    return {
        "store_id": store.pk,
        "store_code": store.code,
        "environment": FiscalDocument.Environment.HOMOLOGATION,
        "ready": not issues,
        "active_stocked_products": stocked_products.count(),
        "issues": issues,
        "transmission_enabled": False,
    }


@transaction.atomic
def prepare_nfce(*, sale_id, actor_id, environment=FiscalDocument.Environment.HOMOLOGATION):
    if environment != FiscalDocument.Environment.HOMOLOGATION:
        raise FiscalRuleViolation("A preparação está limitada ao ambiente de homologação.")

    sale = Sale.objects.select_for_update().select_related("store").filter(pk=sale_id).first()
    if not sale:
        raise FiscalRuleViolation("Venda não encontrada.")
    if sale.status != Sale.Status.COMPLETED:
        raise FiscalRuleViolation("Somente vendas concluídas podem gerar NFC-e.")

    document = FiscalDocument.objects.select_for_update().filter(sale=sale).first()
    editable_statuses = (FiscalDocument.Status.DRAFT, FiscalDocument.Status.READY)
    if document and document.status not in editable_statuses:
        return document, False
    created = document is None

    issuer = sale.store.fiscal_profile if hasattr(sale.store, "fiscal_profile") else None
    config = None
    if issuer:
        config = issuer.nfce_configs.filter(
            environment=FiscalNfceConfig.Environment.HOMOLOGATION,
        ).first()

    if document is None:
        document = FiscalDocument.objects.create(
            sale=sale, store=sale.store, issuer=issuer, config=config,
            environment=environment, prepared_by_id=actor_id,
        )
    else:
        document.issuer = issuer
        document.config = config
        document.prepared_by_id = actor_id
        document.lines.all().delete()
        document.payments.all().delete()

    sale_items = list(sale.items.select_related("product").all())
    active_payments = list(sale.payments.exclude(status="CANCELLED"))
    issues = _configuration_issues(
        issuer, config,
        products=[item.product for item in sale_items],
        payment_methods=[payment.method for payment in active_payments],
    )
    issuer_products = {}
    if issuer:
        tax_rules = FiscalTaxRule.objects.filter(
            issuer=issuer, operation=FiscalTaxRule.Operation.SALE, active=True,
        )
        issuer_products = {rule.product_id: rule for rule in tax_rules}

    for sale_item in sale_items:
        product = sale_item.product
        try:
            fiscal_data = product.fiscal_data
        except ProductFiscalData.DoesNotExist:
            fiscal_data = None
        if fiscal_data and not fiscal_data.active:
            fiscal_data = None
        rule = issuer_products.get(product.pk)
        FiscalDocumentLine.objects.create(
            document=document,
            product=product,
            sku=product.sku,
            description=product.name,
            ncm=fiscal_data.ncm if fiscal_data else "",
            cest=fiscal_data.cest if fiscal_data else "",
            origin=fiscal_data.origin if fiscal_data else "",
            cfop=rule.cfop if rule else "",
            icms_code=rule.icms_code if rule else "",
            icms_rate=rule.icms_rate if rule else None,
            pis_code=rule.pis_code if rule else "",
            pis_rate=rule.pis_rate if rule else None,
            cofins_code=rule.cofins_code if rule else "",
            cofins_rate=rule.cofins_rate if rule else None,
            quantity=sale_item.quantity,
            unit=(fiscal_data.commercial_unit if fiscal_data and fiscal_data.commercial_unit else product.unit),
            unit_price=sale_item.unit_price,
            discount=sale_item.discount,
            total=sale_item.line_total,
        )

    payment_mappings = {
        mapping.payment_method: mapping
        for mapping in FiscalPaymentMapping.objects.filter(
            issuer=issuer, active=True,
            payment_method__in=[payment.method for payment in active_payments],
        )
    } if issuer else {}
    for payment in active_payments:
        mapping = payment_mappings.get(payment.method)
        FiscalDocumentPayment.objects.create(
            document=document, method=payment.method,
            sefaz_code=mapping.sefaz_code if mapping else "", amount=payment.amount,
        )
    if not sale.payments.exclude(status="CANCELLED").exists():
        issues.append("A venda não possui formas de pagamento para compor a NFC-e.")

    document.issuer_snapshot = _issuer_snapshot(issuer)
    document.config_snapshot = ({
        "environment": config.environment,
        "series": config.series,
        "csc_id": config.csc_id,
    } if config else {})
    document.validation_issues = issues
    document.status = FiscalDocument.Status.DRAFT if issues else FiscalDocument.Status.READY
    document.prepared_at = timezone.now()
    document.save(update_fields=(
        "issuer", "config", "prepared_by", "issuer_snapshot", "config_snapshot", "validation_issues", "status", "prepared_at",
        "updated_at",
    ))
    logger.info(
        "nfce_preparation request_id=%s sale_id=%s store_id=%s environment=%s status=%s validation_issue_count=%s",
        current_request_id(), sale.pk, sale.store_id, document.environment, document.status,
        len(document.validation_issues),
    )
    return document, created
