from rest_framework import serializers
import zipfile
from .models import Project


class CreateProjectSerializer(serializers.Serializer):
    name = serializers.CharField(
        max_length=150,
        allow_blank=False,
        trim_whitespace=True,
    )

    password = serializers.CharField(
        max_length=255,
        allow_blank=False,
        write_only=True,
    )

    def validate_name(self, value):
        if Project.objects.filter(name=value).exists():
            raise serializers.ValidationError(
                "A project with this name already exists."
            )

        return value


class JoinProjectSerializer(serializers.Serializer):
    name = serializers.CharField(
        max_length=150,
        allow_blank=False,
        trim_whitespace=True,
    )

    password = serializers.CharField(
        max_length=255,
        allow_blank=False,
        write_only=True,
    )
    
class TestPackageUploadSerializer(serializers.Serializer):
    file = serializers.FileField()

    def validate_file(self, value):
        if not value.name.lower().endswith(".zip"):
            raise serializers.ValidationError(
                "Only ZIP files are supported."
            )

        if not zipfile.is_zipfile(value):
            raise serializers.ValidationError(
                "The uploaded file is not a valid ZIP archive."
            )

        value.seek(0)

        return value