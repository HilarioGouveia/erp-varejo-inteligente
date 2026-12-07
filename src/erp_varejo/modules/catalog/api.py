from django.db import IntegrityError, transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from .models import Product, ProductBrand, ProductCategory
from .serializers import ProductBrandSerializer, ProductCategorySerializer, ProductSerializer
from erp_varejo.modules.security.access import accessible_workspaces, get_store_context


class ProductViewSet(ModelViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer

    def get_queryset(self):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        if store:
            queryset = Product.objects.filter(workspace=store.workspace)
        elif self.request.user.is_superuser:
            queryset = Product.objects.all()
        else:
            queryset = Product.objects.filter(workspace__in=accessible_workspaces(self.request.user)).distinct()
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search) | Q(sku__icontains=search) | Q(barcode__icontains=search)
                | Q(description__icontains=search) | Q(variant_group__icontains=search)
                | Q(variant_label__icontains=search) | Q(brand__name__icontains=search)
                | Q(category__name__icontains=search) | Q(subcategory__name__icontains=search)
            )
        if self.request.query_params.get("active") in ("true", "false"):
            queryset = queryset.filter(active=self.request.query_params["active"] == "true")
        return queryset.select_related("workspace", "category", "subcategory", "brand").prefetch_related("suppliers")

    def perform_create(self, serializer):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        if store:
            workspace_id = store.workspace_id
        else:
            workspace_ids = list(accessible_workspaces(self.request.user).values_list("pk", flat=True))
            if len(workspace_ids) != 1:
                from rest_framework.exceptions import ValidationError
                raise ValidationError({"detail": "Selecione uma loja para definir o workspace do produto."})
            workspace_id = workspace_ids[0]
        try:
            with transaction.atomic():
                serializer.save(workspace_id=workspace_id)
        except IntegrityError as exc:
            raise ValidationError({"detail": "SKU ou código de barras já cadastrado neste workspace."}) from exc

    def perform_update(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as exc:
            raise ValidationError({"detail": "SKU ou código de barras já cadastrado neste workspace."}) from exc

    def destroy(self, request, *args, **kwargs):
        raise ValidationError({"detail": "Produtos não são excluídos para preservar o histórico; inative o cadastro."})


class ProductCategoryViewSet(ReadOnlyModelViewSet):
    queryset = ProductCategory.objects.select_related("parent").all()
    serializer_class = ProductCategorySerializer
    permission_map = {"list": "catalog.view_product", "retrieve": "catalog.view_product"}

    def get_queryset(self):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        if store:
            return self.queryset.filter(workspace=store.workspace)
        if self.request.user.is_superuser:
            return self.queryset
        return self.queryset.filter(workspace__in=accessible_workspaces(self.request.user)).distinct()


class ProductBrandViewSet(ReadOnlyModelViewSet):
    queryset = ProductBrand.objects.all()
    serializer_class = ProductBrandSerializer
    permission_map = {"list": "catalog.view_product", "retrieve": "catalog.view_product"}

    def get_queryset(self):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        if store:
            return self.queryset.filter(workspace=store.workspace)
        if self.request.user.is_superuser:
            return self.queryset
        return self.queryset.filter(workspace__in=accessible_workspaces(self.request.user)).distinct()
