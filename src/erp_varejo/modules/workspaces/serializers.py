from rest_framework import serializers

from .models import Workspace


class WorkspaceOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Workspace
        fields = ("id", "code", "name", "is_demo")
        read_only_fields = fields
