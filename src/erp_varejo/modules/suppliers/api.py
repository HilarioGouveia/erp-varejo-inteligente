from rest_framework.viewsets import ModelViewSet

from .models import Supplier
from .serializers import SupplierSerializer
from erp_varejo.modules.security.access import accessible_workspaces, get_store_context


class SupplierViewSet(ModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer

    def get_queryset(self):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        if store:
            return Supplier.objects.filter(workspace=store.workspace)
        if self.request.user.is_superuser:
            return Supplier.objects.all()
        return Supplier.objects.filter(workspace__in=accessible_workspaces(self.request.user)).distinct()

    def perform_create(self, serializer):
        store = get_store_context(self.request.user, self.request.headers.get("X-ERP-Store-ID"))
        if store:
            workspace_id = store.workspace_id
        else:
            workspace_ids = list(accessible_workspaces(self.request.user).values_list("pk", flat=True))
            if len(workspace_ids) != 1:
                from rest_framework.exceptions import ValidationError
                raise ValidationError({"detail": "Selecione uma loja para definir o workspace do fornecedor."})
            workspace_id = workspace_ids[0]
        serializer.save(workspace_id=workspace_id)
