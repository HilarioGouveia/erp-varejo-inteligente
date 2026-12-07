import re

from django.db import transaction
from rest_framework import serializers

from erp_varejo.modules.security.access import accessible_stores, get_store_context

from .models import (
    Customer, CustomerAddress, CustomerConsent, CustomerPrivacyRequest, LoyaltyEntry, normalize_document,
)


class CustomerSerializer(serializers.ModelSerializer):
    purchase_count = serializers.IntegerField(read_only=True)
    last_purchase_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = Customer
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at", "anonymized_at", "workspace")

    def validate_document(self, value):
        document = normalize_document(value)
        digits = re.sub(r"\D", "", document)
        if len(digits) in (11, 14):
            if len(set(digits)) == 1:
                raise serializers.ValidationError("Informe um CPF/CNPJ válido.")
            if len(digits) == 11:
                values = [int(char) for char in digits]
                first = (sum(v * w for v, w in zip(values[:9], range(10, 1, -1))) * 10) % 11
                first = 0 if first == 10 else first
                second = (sum(v * w for v, w in zip(values[:10], range(11, 1, -1))) * 10) % 11
                second = 0 if second == 10 else second
                if values[9:] != [first, second]:
                    raise serializers.ValidationError("Informe um CPF válido.")
            else:
                values = [int(char) for char in digits]
                def cnpj_digit(numbers, weights):
                    remainder = sum(v * w for v, w in zip(numbers, weights)) % 11
                    return 0 if remainder < 2 else 11 - remainder
                first = cnpj_digit(values[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
                second = cnpj_digit(values[:12] + [first], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
                if values[12:] != [first, second]:
                    raise serializers.ValidationError("Informe um CNPJ válido.")
        return document

    def validate(self, attrs):
        workspace = attrs.get("workspace", getattr(self.instance, "workspace", None))
        request = self.context.get("request")
        if workspace is None and request:
            store = get_store_context(request.user, request.headers.get("X-ERP-Store-ID"))
            if store:
                workspace = store.workspace
            else:
                workspace_ids = list(accessible_stores(request.user).values_list(
                    "workspace_id", flat=True,
                ).distinct())
                if len(workspace_ids) == 1:
                    from erp_varejo.modules.workspaces.models import Workspace
                    workspace = Workspace.objects.get(pk=workspace_ids[0])
        if workspace is None:
            return attrs
        if request and not request.user.is_superuser:
            if not accessible_stores(request.user).filter(workspace=workspace).exists():
                raise serializers.ValidationError({"workspace": "Você não tem acesso a este workspace."})
        if self.instance and workspace.pk != self.instance.workspace_id:
            raise serializers.ValidationError({"workspace": "O workspace do cliente não pode ser alterado."})
        document = normalize_document(attrs.get("document", getattr(self.instance, "document", "")))
        if document and Customer.objects.filter(
            workspace=workspace, document=document,
        ).exclude(pk=self.instance.pk if self.instance else None).exists():
            raise serializers.ValidationError({"document": "Já existe um cliente com este documento neste workspace."})
        return attrs


class CustomerAddressSerializer(serializers.ModelSerializer):
    address_type_display = serializers.CharField(source="get_address_type_display", read_only=True)

    class Meta:
        model = CustomerAddress
        fields = "__all__"
        read_only_fields = ("id", "customer", "created_at", "updated_at")

    def validate_postal_code(self, value):
        digits = re.sub(r"\D", "", value or "")
        if digits and len(digits) != 8:
            raise serializers.ValidationError("O CEP deve conter 8 dígitos.")
        return digits

    def validate_state(self, value):
        value = (value or "").strip().upper()
        if value and not re.fullmatch(r"[A-Z]{2}", value):
            raise serializers.ValidationError("Informe a UF com duas letras.")
        return value

    @transaction.atomic
    def create(self, validated_data):
        if validated_data.get("is_default"):
            CustomerAddress.objects.filter(customer=validated_data["customer"]).update(is_default=False)
        return super().create(validated_data)

    @transaction.atomic
    def update(self, instance, validated_data):
        if validated_data.get("is_default"):
            CustomerAddress.objects.filter(customer=instance.customer).exclude(pk=instance.pk).update(is_default=False)
        return super().update(instance, validated_data)


class CustomerConsentSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerConsent
        fields = "__all__"
        read_only_fields = ("id", "customer", "recorded_by", "recorded_at")

    def validate(self, attrs):
        customer = self.context.get("customer")
        channel = attrs.get("channel", getattr(self.instance, "channel", None))
        if customer and channel == CustomerConsent.Channel.EMAIL and not customer.email:
            raise serializers.ValidationError({"channel": "O cliente não tem e-mail cadastrado."})
        if customer and channel in (
            CustomerConsent.Channel.SMS, CustomerConsent.Channel.WHATSAPP, CustomerConsent.Channel.PHONE,
        ) and not customer.phone:
            raise serializers.ValidationError({"channel": "O cliente não tem telefone cadastrado."})
        if self.instance:
            raise serializers.ValidationError("Consentimentos são eventos imutáveis; registre uma nova decisão.")
        return attrs


class CustomerPrivacyRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerPrivacyRequest
        fields = "__all__"
        read_only_fields = (
            "id", "customer", "reference", "status", "recorded_by", "approved_by", "resolved_by",
            "requested_at", "approved_at", "resolved_at",
        )


class CustomerAnonymizeSerializer(serializers.Serializer):
    privacy_request_id = serializers.IntegerField(min_value=1)


class LoyaltyEntrySerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = LoyaltyEntry
        fields = ("id", "kind", "kind_display", "points", "source_reference", "program_version",
                  "calculation_basis_amount", "points_per_currency", "minimum_sale_amount",
                  "description", "recorded_by", "created_at")
        read_only_fields = fields
