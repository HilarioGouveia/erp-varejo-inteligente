from django.db import transaction
from datetime import timedelta

from django.db.models import Count, DecimalField, F, Max, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from erp_varejo.modules.catalog.models import Product
from erp_varejo.modules.sales.models import Sale, SaleReturn
from .models import Customer, CustomerAddress, CustomerConsent, CustomerPrivacyRequest, LoyaltyEntry
from .serializers import (
    CustomerAddressSerializer, CustomerAnonymizeSerializer, CustomerConsentSerializer,
    CustomerPrivacyRequestSerializer, CustomerSerializer, LoyaltyEntrySerializer,
)
from erp_varejo.modules.security.access import accessible_stores, accessible_workspaces, get_store_context


def _history_entries(sales):
    return [{
        "id": sale.pk,
        "reference": sale.reference,
        "store": sale.store.name,
        "store_code": sale.store.code,
        "status": sale.status,
        "total": sale.total,
        "created_at": sale.created_at,
        "items": [{
            "sku": item.product.sku,
            "description": item.product.name,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "discount": item.discount,
            "total": item.line_total,
        } for item in sale.items.all()],
    } for sale in sales]


def _customer_sales(customer, user):
    return Sale.objects.filter(
        customer=customer,
        store__in=accessible_stores(user),
        store__workspace=customer.workspace,
    ).select_related("store").prefetch_related("items__product").order_by("-created_at")


class CustomerViewSet(ModelViewSet):
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer

    def get_queryset(self):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        if store:
            queryset = Customer.objects.filter(workspace=store.workspace)
        elif self.request.user.is_superuser:
            queryset = Customer.objects.all()
        else:
            queryset = Customer.objects.filter(
                workspace__in=accessible_workspaces(self.request.user),
            ).distinct()
        if self.request.user.is_superuser or self.request.user.has_perm("sales.view_sale"):
            visible_stores = accessible_stores(self.request.user)
            queryset = queryset.annotate(
                purchase_count=Count(
                    "sales", filter=Q(sales__status=Sale.Status.COMPLETED, sales__store__in=visible_stores),
                    distinct=True,
                ),
                last_purchase_at=Max(
                    "sales__created_at",
                    filter=Q(sales__status=Sale.Status.COMPLETED, sales__store__in=visible_stores),
                ),
            )
        search = self.request.query_params.get("search", "").strip()
        if search:
            from .models import normalize_document
            search_filter = Q(name__icontains=search) | Q(email__icontains=search) | Q(phone__icontains=search)
            normalized_document = normalize_document(search)
            if normalized_document:
                search_filter |= Q(document__icontains=normalized_document)
            queryset = queryset.filter(search_filter)
        return queryset

    def perform_create(self, serializer):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        if store is None:
            workspace_ids = list(accessible_stores(self.request.user).values_list(
                "workspace_id", flat=True,
            ).distinct())
            if len(workspace_ids) != 1:
                raise ValidationError({
                    "detail": "Selecione uma loja no cabeçalho X-ERP-Store-ID para definir o workspace do cliente."
                })
            workspace_id = workspace_ids[0]
        else:
            workspace_id = store.workspace_id
        serializer.save(workspace_id=workspace_id)

    @action(detail=False, methods=["get"], url_path="segments")
    def segments(self, request):
        try:
            days = max(7, min(365, int(request.query_params.get("days", 90))))
            frequency = max(2, min(100, int(request.query_params.get("min_frequency", 4))))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Informe days (7–365) e min_frequency (2–100) como números inteiros.") from exc
        cutoff = timezone.now() - timedelta(days=days)
        stores = accessible_stores(request.user)
        return_totals = SaleReturn.objects.filter(sale_id=OuterRef("pk")).values("sale_id").annotate(
            amount=Sum("total_amount"),
        ).values("amount")[:1]
        sales = Sale.objects.filter(
            customer__in=self.get_queryset(), store__in=stores, status=Sale.Status.COMPLETED,
        ).annotate(returned_amount=Coalesce(
            Subquery(return_totals, output_field=DecimalField(max_digits=12, decimal_places=2)),
            Value(0, output_field=DecimalField(max_digits=12, decimal_places=2)),
        )).filter(total__gt=F("returned_amount"))
        all_time = {
            row["customer_id"]: row for row in sales.values("customer_id").annotate(
                purchase_count=Count("id"), last_purchase_at=Max("created_at"),
                net_spend=Sum(F("total") - F("returned_amount")),
            )
        }
        recent = {
            row["customer_id"]: row["purchase_count"]
            for row in sales.filter(created_at__gte=cutoff).values("customer_id").annotate(
                purchase_count=Count("id"),
            )
        }
        customer_queryset = self.get_queryset().filter(active=True, anonymized_at__isnull=True)
        search = request.query_params.get("search", "").strip()
        if search:
            from .models import normalize_document
            customer_filter = Q(name__icontains=search) | Q(email__icontains=search) | Q(phone__icontains=search)
            normalized_document = normalize_document(search)
            if normalized_document:
                customer_filter |= Q(document__icontains=normalized_document)
            customer_queryset = customer_queryset.filter(customer_filter)
        rows = []
        for customer in customer_queryset.order_by("name"):
            stats = all_time.get(customer.pk, {})
            last_purchase = stats.get("last_purchase_at")
            recent_count = recent.get(customer.pk, 0)
            if not last_purchase:
                segment = "NO_PURCHASE"
            elif last_purchase >= cutoff:
                segment = "FREQUENT" if recent_count >= frequency else "RECENT"
            else:
                segment = "AT_RISK"
            rows.append({
                "customer_id": customer.pk, "name": customer.name, "segment": segment,
                "purchase_count": stats.get("purchase_count", 0), "recent_purchase_count": recent_count,
                "last_purchase_at": last_purchase,
                "net_spend": stats.get("net_spend") or 0,
            })
        page = self.paginate_queryset(rows)
        if page is not None:
            response = self.get_paginated_response(page)
            response.data["segment_counts"] = {
                name: sum(1 for row in rows if row["segment"] == name)
                for name in ("NO_PURCHASE", "RECENT", "FREQUENT", "AT_RISK")
            }
            response.data["rules"] = {"days": days, "min_frequency": frequency}
            return response
        return Response(rows)

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        customer = self.get_object()
        queryset = _customer_sales(customer, request.user)
        page = self.paginate_queryset(queryset)
        sales = page if page is not None else queryset
        result = _history_entries(sales)
        if page is not None:
            return self.get_paginated_response(result)
        return Response(result)

    @action(detail=True, methods=["get"], url_path="export")
    def export(self, request, pk=None):
        customer = self.get_object()
        if not request.user.is_superuser and not request.user.has_perm("sales.view_sale"):
            raise PermissionDenied("Seu perfil não pode exportar o histórico transacional deste cliente.")
        return Response({
            "customer": CustomerSerializer(customer).data,
            "addresses": CustomerAddressSerializer(customer.addresses.all(), many=True).data,
            "consents": CustomerConsentSerializer(customer.consent_events.all(), many=True).data,
            "privacy_requests": CustomerPrivacyRequestSerializer(customer.privacy_requests.all(), many=True).data,
            "sales": _history_entries(_customer_sales(customer, request.user)),
            "loyalty_balance_visible_stores": customer.loyalty_entries.filter(
                sale__store__in=accessible_stores(request.user),
            ).aggregate(total=Sum("points"))["total"] or 0,
            "loyalty_entries_visible_stores": LoyaltyEntrySerializer(customer.loyalty_entries.filter(
                sale__store__in=accessible_stores(request.user),
            ).order_by("-created_at", "-id"), many=True).data,
        })

    @action(detail=True, methods=["get", "post"], url_path="addresses")
    def addresses(self, request, pk=None):
        customer = self.get_object()
        if request.method == "GET":
            return Response(CustomerAddressSerializer(customer.addresses.all(), many=True).data)
        serializer = CustomerAddressSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        address = serializer.save(customer=customer)
        return Response(CustomerAddressSerializer(address).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["patch", "delete"], url_path=r"addresses/(?P<address_id>[^/.]+)")
    def address_detail(self, request, pk=None, address_id=None):
        customer = self.get_object()
        address = customer.addresses.filter(pk=address_id).first()
        if not address:
            raise NotFound("Endereço não encontrado para este cliente.")
        if request.method == "DELETE":
            address.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        serializer = CustomerAddressSerializer(
            address, data=request.data, partial=True, context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        return Response(CustomerAddressSerializer(serializer.save()).data)

    @action(detail=True, methods=["get", "post"], url_path="consents")
    def consents(self, request, pk=None):
        customer = self.get_object()
        if request.method == "GET":
            return Response(CustomerConsentSerializer(customer.consent_events.all(), many=True).data)
        if not customer.active or customer.anonymized_at:
            raise ValidationError("Não é possível registrar consentimento em um cadastro inativo ou anonimizado.")
        serializer = CustomerConsentSerializer(
            data=request.data, context={**self.get_serializer_context(), "customer": customer},
        )
        serializer.is_valid(raise_exception=True)
        event = serializer.save(customer=customer, recorded_by=request.user)
        return Response(CustomerConsentSerializer(event).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get", "post"], url_path="privacy-requests")
    def privacy_requests(self, request, pk=None):
        customer = self.get_object()
        if request.method == "GET":
            return Response(CustomerPrivacyRequestSerializer(customer.privacy_requests.all(), many=True).data)
        serializer = CustomerPrivacyRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request_record = serializer.save(customer=customer, recorded_by=request.user)
        return Response(CustomerPrivacyRequestSerializer(request_record).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], url_path="loyalty")
    def loyalty(self, request, pk=None):
        customer = self.get_object()
        entries = customer.loyalty_entries.filter(
            sale__store__in=accessible_stores(request.user),
        ).select_related("recorded_by").order_by("-created_at", "-id")
        balance = entries.aggregate(total=Sum("points"))["total"] or 0
        page = self.paginate_queryset(entries)
        if page is not None:
            response = self.get_paginated_response(LoyaltyEntrySerializer(page, many=True).data)
            response.data["balance"] = balance
            return response
        return Response({"balance": balance, "entries": LoyaltyEntrySerializer(entries, many=True).data})

    @action(detail=True, methods=["post"], url_path="anonymize")
    @transaction.atomic
    def anonymize(self, request, pk=None):
        customer = Customer.objects.select_for_update().get(pk=self.get_object().pk)
        if customer.anonymized_at:
            raise ValidationError("Este cadastro já foi anonimizado.")
        serializer = CustomerAnonymizeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request_record = CustomerPrivacyRequest.objects.select_for_update().filter(
            pk=serializer.validated_data["privacy_request_id"],
            customer=customer,
            kind=CustomerPrivacyRequest.Kind.ANONYMIZATION,
            status=CustomerPrivacyRequest.Status.APPROVED,
        ).first()
        if not request_record:
            raise ValidationError("É necessária uma solicitação de anonimização aprovada para este cliente.")
        customer.addresses.all().delete()
        customer.name = "Cliente anonimizado"
        customer.document = ""
        customer.email = ""
        customer.phone = ""
        customer.birth_date = None
        customer.active = False
        customer.anonymized_at = timezone.now()
        customer.save(update_fields=(
            "name", "document", "email", "phone", "birth_date", "active", "anonymized_at", "updated_at",
        ))
        request_record.status = CustomerPrivacyRequest.Status.COMPLETED
        request_record.resolved_by = request.user
        request_record.resolved_at = timezone.now()
        request_record.save(update_fields=("status", "resolved_by", "resolved_at"))
        return Response({"customer": CustomerSerializer(customer).data, "privacy_request": CustomerPrivacyRequestSerializer(request_record).data})
