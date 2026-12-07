from django.conf import settings
from django.db import models

from erp_varejo.modules.inventory.models import Store
from erp_varejo.modules.workspaces.models import Workspace


class UserWorkspaceAccess(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="workspace_accesses")
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="user_accesses")
    active = models.BooleanField(default=True)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="granted_workspace_accesses")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("user", "workspace"), name="uniq_user_workspace_access")]
        permissions = [("manage_userworkspaceaccess", "Can assign users to workspaces")]
        ordering = ("user__username", "workspace__code")

    def __str__(self):
        return f"{self.user} — {self.workspace}"


class UserStoreAccess(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="store_accesses")
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name="user_accesses")
    active = models.BooleanField(default=True)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="granted_store_accesses")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("user", "store"), name="uniq_user_store_access")]
        permissions = [("manage_userstoreaccess", "Can assign users to stores")]
        ordering = ("user__username", "store__code")

    def __str__(self):
        return f"{self.user} — {self.store}"
