from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from erp_varejo.modules.sales.models import Sale
from erp_varejo.modules.security.access import (
    accessible_stores, accessible_workspaces, get_store_context, scope_by_store,
)

from .application import FiscalRuleViolation, get_nfce_readiness, prepare_nfce
from .models import (
    FiscalDocument, FiscalIssuerProfile, FiscalNfceConfig, FiscalPaymentMapping,
    FiscalTaxRule, ProductFiscalData,
)
from .serializers import (
    FiscalDocumentPrepareSerializer, FiscalDocumentSerializer, FiscalIssuerProfileSerializer,
    FiscalNfceConfigSerializer, FiscalPaymentMappingSerializer, FiscalTaxRuleSerializer,
    ProductFiscalDataSerializer,
)


class FiscalIssuerProfileViewSet(ModelViewSet):
    queryset = FiscalIssuerProfile.objects.select_related("store").all()
    serializer_class = FiscalIssuerProfileSerializer

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user, "store",
                              self.request.headers.get("X-ERP-Store-ID"))


class FiscalNfceConfigViewSet(ModelViewSet):
    queryset = FiscalNfceConfig.objects.select_related("issuer", "issuer__store").all()
    serializer_class = FiscalNfceConfigSerializer

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user, "issuer__store",
                              self.request.headers.get("X-ERP-Store-ID"))


class ProductFiscalDataViewSet(ModelViewSet):
    queryset = ProductFiscalData.objects.select_related("product").all()
    serializer_class = ProductFiscalDataSerializer

    def get_queryset(self):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        workspaces = [store.workspace_id] if store else accessible_workspaces(self.request.user).values_list(
            "pk", flat=True,
        )
        return super().get_queryset().filter(product__workspace_id__in=workspaces)


class FiscalTaxRuleViewSet(ModelViewSet):
    queryset = FiscalTaxRule.objects.select_related("issuer", "issuer__store", "product").all()
    serializer_class = FiscalTaxRuleSerializer

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user, "issuer__store",
                              self.request.headers.get("X-ERP-Store-ID"))


class FiscalPaymentMappingViewSet(ModelViewSet):
    queryset = FiscalPaymentMapping.objects.select_related("issuer", "issuer__store").all()
    serializer_class = FiscalPaymentMappingSerializer

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user, "issuer__store",
                              self.request.headers.get("X-ERP-Store-ID"))


class FiscalDocumentViewSet(ReadOnlyModelViewSet):
    queryset = FiscalDocument.objects.select_related("sale", "store", "issuer", "config", "prepared_by").prefetch_related(
        "lines", "payments",
    )
    serializer_class = FiscalDocumentSerializer

    def get_queryset(self):
        return scope_by_store(super().get_queryset(), self.request.user,
                              selected_store_id=self.request.headers.get("X-ERP-Store-ID"))

    @action(detail=False, methods=["get"], url_path="readiness")
    def readiness(self, request):
        store = get_store_context(request.user, request.headers.get("X-ERP-Store-ID"))
        if not store:
            raise ValidationError("Selecione o workspace da loja no cabeçalho X-ERP-Store-ID.")
        return Response(get_nfce_readiness(store))

    @action(detail=False, methods=["post"], url_path="prepare")
    def prepare(self, request):
        serializer = FiscalDocumentPrepareSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        selected_store_id = request.headers.get("X-ERP-Store-ID")
        sale = Sale.objects.filter(
            pk=data["sale_id"], store__in=accessible_stores(request.user),
        ).first()
        if sale and selected_store_id and str(sale.store_id) != selected_store_id:
            raise ValidationError("A venda não pertence ao workspace selecionado.")
        if not sale:
            raise NotFound("Venda não encontrada.")
        try:
            document, created = prepare_nfce(
                sale_id=sale.pk, actor_id=request.user.pk, environment=data["environment"],
            )
        except FiscalRuleViolation as exc:
            raise ValidationError(str(exc)) from exc
        document = self.get_queryset().get(pk=document.pk)
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(FiscalDocumentSerializer(document).data, status=response_status)
