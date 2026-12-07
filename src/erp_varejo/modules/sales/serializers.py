from decimal import Decimal
import re

from rest_framework import serializers

from .models import (CashRegister, Sale, SaleItem, SalePayment, SaleRefund, SaleReturn, SaleReturnItem,
                     SalesOrder, SalesOrderEvent, SalesOrderItem, StockReservation)


class SaleItemSerializer(serializers.ModelSerializer):
    cost_total = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True, allow_null=True)

    class Meta:
        model = SaleItem
        fields = ("id", "product", "quantity", "unit_price", "unit_cost_snapshot", "cost_total", "discount")
        read_only_fields = ("id", "unit_price", "unit_cost_snapshot", "cost_total")


class CheckoutItemSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), required=False, default=0)


class CashRegisterSerializer(serializers.ModelSerializer):
    store_id = serializers.IntegerField(write_only=True, required=False)

    class Meta:
        model = CashRegister
        fields = ("id", "store", "store_id", "code", "name", "active", "created_at")
        read_only_fields = ("id", "store", "created_at")
        validators = []

    def validate_code(self, value):
        value = value.strip().upper()
        if self.instance and CashRegister.objects.filter(store=self.instance.store, code=value).exclude(
            pk=self.instance.pk,
        ).exists():
            raise serializers.ValidationError("Este código de PDV já está cadastrado nesta loja.")
        return value


class CheckoutSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=55)
    store_id = serializers.IntegerField()
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    items = CheckoutItemSerializer(many=True)
    payments = serializers.ListField(child=serializers.DictField(), allow_empty=False)


class CheckoutPaymentSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=SalePayment.Method.choices)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    due_date = serializers.DateField(required=False)


class SaleRefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleRefund
        fields = ("id", "payment", "sale_return", "cash_session", "amount", "reason", "status", "requested_by",
                  "processed_by", "created_at", "processed_at", "gateway_attempt", "gateway_order_id",
                  "gateway_payment_id", "gateway_refund_id", "gateway_status", "gateway_attempt_count",
                  "gateway_last_attempt_at", "gateway_error", "gateway_overpayment")
        read_only_fields = fields


class SalePaymentSerializer(serializers.ModelSerializer):
    refunds = SaleRefundSerializer(many=True, read_only=True)
    status = serializers.CharField(source="effective_status", read_only=True)

    class Meta:
        model = SalePayment
        fields = ("id", "method", "amount", "due_date", "status", "gateway_provider", "gateway_order_id",
                  "gateway_payment_id", "refunds", "created_at")


class SaleReturnItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleReturnItem
        fields = ("id", "sale_item", "quantity", "amount")
        read_only_fields = fields


class SaleReturnSerializer(serializers.ModelSerializer):
    items = SaleReturnItemSerializer(many=True, read_only=True)
    refunds = SaleRefundSerializer(many=True, read_only=True)

    class Meta:
        model = SaleReturn
        fields = ("id", "sale", "reference", "reason", "total_amount", "credited_amount",
                  "refund_amount", "created_by", "created_at", "items")
        fields += ("refunds",)
        read_only_fields = fields


class SaleCancellationSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=240, trim_whitespace=True)


class SaleReturnItemInputSerializer(serializers.Serializer):
    sale_item_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))


class SaleReturnCreateSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=240, trim_whitespace=True)
    items = SaleReturnItemInputSerializer(many=True, allow_empty=False)


class SaleSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, read_only=True)
    payments = SalePaymentSerializer(many=True, read_only=True)
    returns = SaleReturnSerializer(many=True, read_only=True)

    class Meta:
        model = Sale
        fields = ("id", "reference", "channel", "external_reference", "store", "cash_session", "customer", "status", "total", "created_at",
                  "created_by", "cancellation_reason", "canceled_at", "canceled_by", "items", "payments", "returns")
        read_only_fields = fields


class SalesOrderItemInputSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    discount = serializers.DecimalField(max_digits=12, decimal_places=2,
                                        min_value=Decimal("0"), required=False,
                                        default=Decimal("0"))


class SalesOrderCreateSerializer(serializers.Serializer):
    store_id = serializers.IntegerField(min_value=1)
    customer_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    channel = serializers.ChoiceField(choices=tuple(
        choice for choice in Sale.Channel.choices if choice[0] != Sale.Channel.POS
    ))
    external_reference = serializers.CharField(max_length=100, trim_whitespace=True)
    fulfillment = serializers.ChoiceField(choices=SalesOrder.Fulfillment.choices)
    delivery_address = serializers.DictField(required=False, default=dict)
    items = SalesOrderItemInputSerializer(many=True, allow_empty=False)

    def validate(self, attrs):
        product_ids = [item["product_id"] for item in attrs["items"]]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError({"items": "Cada produto deve aparecer uma única vez."})
        if attrs["fulfillment"] == SalesOrder.Fulfillment.DELIVERY:
            address = attrs.get("delivery_address", {})
            required = ("street", "number", "city", "state", "postal_code")
            missing = [key for key in required if not str(address.get(key, "")).strip()]
            if missing:
                raise serializers.ValidationError({
                    "delivery_address": f"Informe endereço, número, cidade, UF e CEP; faltam: {', '.join(missing)}."
                })
            if len(str(address["state"]).strip()) != 2:
                raise serializers.ValidationError({"delivery_address": "A UF precisa ter duas letras."})
            state = str(address["state"]).strip().upper()
            if not state.isalpha():
                raise serializers.ValidationError({"delivery_address": "A UF precisa conter somente letras."})
            postal_code = str(address["postal_code"]).strip()
            digits = "".join(character for character in postal_code if character.isdigit())
            if not re.fullmatch(r"\d{5}-?\d{3}", postal_code):
                raise serializers.ValidationError({"delivery_address": "Informe um CEP com oito dígitos."})
            address["state"] = state
            address["postal_code"] = f"{digits[:5]}-{digits[5:]}"
        elif attrs.get("delivery_address"):
            raise serializers.ValidationError({"delivery_address": "Informe endereço somente para entrega."})
        return attrs


class StockReservationSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockReservation
        fields = ("id", "quantity", "status", "expires_at", "created_at", "released_at")
        read_only_fields = fields


class SalesOrderItemSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    reservations = StockReservationSerializer(many=True, read_only=True)

    class Meta:
        model = SalesOrderItem
        fields = ("id", "product", "product_sku", "product_name", "quantity", "unit_price",
                  "discount", "reservations")


class SalesOrderEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.username", read_only=True, default="Sistema")

    class Meta:
        model = SalesOrderEvent
        fields = ("id", "kind", "status", "payment_status", "note", "actor", "actor_name", "created_at")


class SalesOrderSerializer(serializers.ModelSerializer):
    store_name = serializers.CharField(source="store.name", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True, default="")
    items = SalesOrderItemSerializer(many=True, read_only=True)
    events = SalesOrderEventSerializer(many=True, read_only=True)

    class Meta:
        model = SalesOrder
        fields = ("id", "workspace", "store", "store_name", "customer", "customer_name",
                  "channel", "external_reference", "fulfillment", "status", "payment_status",
                  "payment_method", "delivery_address", "items", "total", "reservation_expires_at",
                  "sale", "created_by", "created_at", "updated_at", "completed_at", "events",
                  "cancelled_at", "cancellation_reason")
        read_only_fields = fields


class SalesOrderPaymentSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=(
        SalesOrder.PaymentStatus.PAID, SalesOrder.PaymentStatus.FAILED,
    ))
    method = serializers.ChoiceField(choices=(
        SalePayment.Method.CASH, SalePayment.Method.PIX, SalePayment.Method.DEBIT_CARD,
        SalePayment.Method.CREDIT_CARD, SalePayment.Method.VOUCHER, SalePayment.Method.OTHER,
    ), required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["status"] == SalesOrder.PaymentStatus.PAID and not attrs.get("method"):
            raise serializers.ValidationError({"method": "Informe a forma de pagamento confirmada."})
        return attrs


class SalesOrderCancellationSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=240, trim_whitespace=True)
