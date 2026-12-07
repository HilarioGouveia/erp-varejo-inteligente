from rest_framework.viewsets import ReadOnlyModelViewSet

from erp_varejo.modules.security.access import accessible_workspaces

from .models import Workspace
from .serializers import WorkspaceOptionSerializer


class WorkspaceOptionViewSet(ReadOnlyModelViewSet):
    queryset = Workspace.objects.all()
    serializer_class = WorkspaceOptionSerializer
    permission_map = {
        "list": {"GET": "inventory.add_store"},
        "retrieve": {"GET": "inventory.add_store"},
    }

    def get_queryset(self):
        return accessible_workspaces(self.request.user).filter(active=True)
