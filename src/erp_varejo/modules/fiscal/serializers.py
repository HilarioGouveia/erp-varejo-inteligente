from rest_framework import serializers

from erp_varejo.modules.security.access import accessible_stores, accessible_workspaces, get_store_context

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


def _request_context_store(serializer):
    request = serializer.context.get("request")
    if request is None:
        return None
    return get_store_context(request.user, request.headers.get("X-ERP-Store-ID"))


class FiscalIssuerProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalIssuerProfile
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        store = attrs.get("store", getattr(self.instance, "store", None))
        request = self.context.get("request")
        if store and request:
            if not accessible_stores(request.user).filter(pk=store.pk).exists():
                raise serializers.ValidationError({"store": "Você não tem acesso a esta loja."})
            selected_store = _request_context_store(self)
            if selected_store and selected_store.pk != store.pk:
                raise serializers.ValidationError({"store": "O emitente deve pertencer ao workspace selecionado."})
        if self.instance and store and store.pk != self.instance.store_id:
            raise serializers.ValidationError({"store": "A loja do perfil fiscal não pode ser alterada."})
        state = attrs.get("state", getattr(self.instance, "state", "SC"))
        if state != "SC":
            raise serializers.ValidationError({"state": "Esta preparação fiscal está limitada a Santa Catarina."})
        return attrs


class FiscalNfceConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalNfceConfig
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        issuer = attrs.get("issuer", getattr(self.instance, "issuer", None))
        request = self.context.get("request")
        if issuer and request:
            if not accessible_stores(request.user).filter(pk=issuer.store_id).exists():
                raise serializers.ValidationError({"issuer": "Você não tem acesso à loja deste emitente."})
            selected_store = _request_context_store(self)
            if selected_store and selected_store.pk != issuer.store_id:
                raise serializers.ValidationError({"issuer": "O emitente deve pertencer ao workspace selecionado."})
        environment = attrs.get("environment", getattr(self.instance, "environment", None))
        if environment != FiscalNfceConfig.Environment.HOMOLOGATION:
            raise serializers.ValidationError({"environment": "A configuração desta fase aceita somente homologação."})
        return attrs


class ProductFiscalDataSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductFiscalData
        fields = "__all__"
        read_only_fields = ("id", "updated_at")

    def validate(self, attrs):
        product = attrs.get("product", getattr(self.instance, "product", None))
        store = _request_context_store(self)
        request = self.context.get("request")
        if product and request:
            if store and product.workspace_id != store.workspace_id:
                raise serializers.ValidationError({"product": "O produto não pertence ao catálogo deste workspace."})
            if not accessible_workspaces(request.user).filter(pk=product.workspace_id).exists():
                raise serializers.ValidationError({"product": "Você não tem acesso ao catálogo fiscal deste produto."})
        return attrs


class FiscalTaxRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalTaxRule
        fields = "__all__"
        read_only_fields = ("id", "updated_at")

    def validate(self, attrs):
        issuer = attrs.get("issuer", getattr(self.instance, "issuer", None))
        product = attrs.get("product", getattr(self.instance, "product", None))
        store = _request_context_store(self)
        if issuer and store and issuer.store_id != store.pk:
            raise serializers.ValidationError({"issuer": "O emitente deve pertencer ao workspace selecionado."})
        if issuer and product and issuer.store.workspace_id != product.workspace_id:
            raise serializers.ValidationError({"product": "O produto não pertence ao catálogo deste workspace."})
        request = self.context.get("request")
        if issuer and request and not accessible_stores(request.user).filter(pk=issuer.store_id).exists():
            raise serializers.ValidationError({"issuer": "Você não tem acesso à loja deste emitente."})
        return attrs


class FiscalPaymentMappingSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalPaymentMapping
        fields = "__all__"
        read_only_fields = ("id", "updated_at")

    def validate(self, attrs):
        issuer = attrs.get("issuer", getattr(self.instance, "issuer", None))
        store = _request_context_store(self)
        if issuer and store and issuer.store_id != store.pk:
            raise serializers.ValidationError({"issuer": "O emitente deve pertencer ao workspace selecionado."})
        request = self.context.get("request")
        if issuer and request and not accessible_stores(request.user).filter(pk=issuer.store_id).exists():
            raise serializers.ValidationError({"issuer": "Você não tem acesso à loja deste emitente."})
        return attrs


class FiscalDocumentLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalDocumentLine
        fields = "__all__"


class FiscalDocumentPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalDocumentPayment
        fields = "__all__"


class FiscalDocumentSerializer(serializers.ModelSerializer):
    lines = FiscalDocumentLineSerializer(many=True, read_only=True)
    payments = FiscalDocumentPaymentSerializer(many=True, read_only=True)

    class Meta:
        model = FiscalDocument
        fields = (
            "id", "sale", "store", "issuer", "config", "environment", "status", "validation_issues",
            "issuer_snapshot", "config_snapshot", "number", "series", "access_key", "protocol", "xml",
            "sefaz_response", "qr_code_url", "prepared_by", "prepared_at", "authorized_at", "cancelled_at",
            "created_at", "updated_at", "lines", "payments",
        )
        read_only_fields = fields


class FiscalDocumentPrepareSerializer(serializers.Serializer):
    sale_id = serializers.IntegerField(min_value=1)
    environment = serializers.ChoiceField(
        choices=FiscalDocument.Environment.choices,
        default=FiscalDocument.Environment.HOMOLOGATION,
    )

    def validate_environment(self, value):
        if value != FiscalDocument.Environment.HOMOLOGATION:
            raise serializers.ValidationError("O fluxo preparado nesta fase só aceita homologação.")
        return value
