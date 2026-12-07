import re

from django.db import models
from django.db.models import Q

from erp_varejo.modules.workspaces.models import Workspace


def normalize_document(value):
    value = (value or "").strip().upper()
    if value and re.fullmatch(r"[0-9.\-/\s]+", value):
        return re.sub(r"\D", "", value)
    return value


class Supplier(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="suppliers")
    name = models.CharField(max_length=180)
    document = models.CharField(max_length=20, blank=True, db_index=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(
            fields=("workspace", "document"), condition=~Q(document=""),
            name="uniq_supplier_document_workspace",
        )]

    def save(self, *args, **kwargs):
        self.document = normalize_document(self.document)
        self.name = self.name.strip()
        if self.email:
            self.email = self.email.strip().lower()
        if self.phone:
            self.phone = self.phone.strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name
