import copy

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as ModelValidationError
from rest_framework import serializers

from .models import Project, Task

User = get_user_model()


class ModelCleanMixin:
    """Run the model's clean() so the API enforces the same rules as the forms."""

    def validate(self, attrs):
        obj = copy.copy(self.instance) if self.instance else self.Meta.model()
        for name, value in attrs.items():
            if name != "members":  # many-to-many, cannot be set directly
                setattr(obj, name, value)
        try:
            obj.clean()
        except ModelValidationError as exc:
            raise serializers.ValidationError(exc.message_dict)
        return attrs


class ProjectSerializer(ModelCleanMixin, serializers.ModelSerializer):
    owner = serializers.ReadOnlyField(source="owner.username")
    members = serializers.SlugRelatedField(
        slug_field="username",
        many=True,
        required=False,
        queryset=User.objects.filter(is_active=True),
    )
    progress = serializers.ReadOnlyField()

    class Meta:
        model = Project
        fields = [
            "id", "name", "description", "owner", "members", "start_date", "due_date",
            "progress", "created_at", "updated_at",
        ]


class TaskSerializer(ModelCleanMixin, serializers.ModelSerializer):
    assignee = serializers.SlugRelatedField(
        slug_field="username",
        allow_null=True,
        required=False,
        queryset=User.objects.filter(is_active=True),
    )
    is_overdue = serializers.ReadOnlyField()

    class Meta:
        model = Task
        fields = [
            "id", "project", "title", "description", "assignee", "status", "priority",
            "due_date", "is_overdue", "created_at", "updated_at",
        ]

    def get_fields(self):
        fields = super().get_fields()
        # TaskPermission checks the right to assign; this limits it to the user's own projects.
        user = self.context["request"].user
        projects = Project.objects.all()
        fields["project"].queryset = (
            projects if user.is_superuser else projects.filter(owner=user)
        )
        return fields

    def validate_project(self, project):
        if self.instance and self.instance.project_id != project.id:
            raise serializers.ValidationError("A task cannot be moved to another project.")
        return project
