from pathlib import PurePosixPath
from .models import RunAttempt

from rest_framework import serializers


class CreateTestRunSerializer(serializers.Serializer):
    package_id = serializers.IntegerField(
        min_value=1,
    )

    selection_type = serializers.ChoiceField(
        choices=[
            "file",
            "folder",
        ]
    )

    path = serializers.CharField(
        max_length=1000,
        allow_blank=False,
        trim_whitespace=True,
    )

    def validate_path(self, value):
        value = value.replace("\\", "/").strip()

        path = PurePosixPath(value)

        if path.is_absolute():
            raise serializers.ValidationError(
                "Absolute paths are not allowed."
            )

        if ".." in path.parts:
            raise serializers.ValidationError(
                "Parent directory paths are not allowed."
            )

        normalized = str(path)

        if normalized in {
            "",
            ".",
        }:
            raise serializers.ValidationError(
                "A file or folder path is required."
            )

        return normalized
    
class RunAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = RunAttempt

        fields = [
            "id",
            "test_run",
            "attempt_number",
            "status",
            "workspace_path",
            "project_root",
            "preparation_error",
            "workspace_prepared_at",
            "started_at",
            "finished_at",
            "created_at",
            "updated_at",
        ]

        read_only_fields = fields    
    