from rest_framework import serializers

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