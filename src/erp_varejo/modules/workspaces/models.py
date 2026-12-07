from django.db import models


class Workspace(models.Model):
    """Company or retail group that owns branches and a shared customer base."""

    code = models.SlugField(max_length=48, unique=True)
    name = models.CharField(max_length=160)
    active = models.BooleanField(default=True)
    is_demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name
