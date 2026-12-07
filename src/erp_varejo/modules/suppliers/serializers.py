from rest_framework import serializers

from erp_varejo.modules.security.access import accessible_workspaces, get_store_context

from .models import Supplier, normalize_document


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"
        read_only_fields = ("id", "created_at", "workspace")

    def validate_document(self, value):
        return normalize_document(value)

    def validate(self, attrs):
        request = self.context.get("request")
        if self.instance:
            workspace = self.instance.workspace
        elif request:
            store = get_store_context(request.user, request.headers.get("X-ERP-Store-ID"))
            workspace_ids = list(accessible_workspaces(request.user).values_list("pk", flat=True))
            if store:
                workspace = store.workspace
            elif len(workspace_ids) == 1:
                from erp_varejo.modules.workspaces.models import Workspace
                workspace = Workspace.objects.get(pk=workspace_ids[0])
            else:
                raise serializers.ValidationError({"detail": "Selecione uma loja para definir o workspace do fornecedor."})
        else:
            workspace = attrs.get("workspace")

        document = attrs.get("document", self.instance.document if self.instance else "")
        if workspace and document:
            duplicates = Supplier.objects.filter(workspace=workspace, document=document)
            if self.instance:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                raise serializers.ValidationError({"document": "Já existe um fornecedor com este documento neste workspace."})
        return attrs
