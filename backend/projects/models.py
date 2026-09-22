# projects/models.py

from django.db import models


class Project(models.Model):
    name = models.CharField(
        max_length=150,
        unique=True,
    )

    password = models.CharField(
        max_length=255,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return self.name
    
class TestPackage(models.Model):
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="test_packages",
    )

    file = models.FileField(
        upload_to="test_packages/",
    )

    original_filename = models.CharField(
        max_length=255,
    )

    version = models.PositiveIntegerField()

    uploaded_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project", "version"],
                name="unique_package_version_per_project",
            )
        ]

        ordering = ["-version"]

    def __str__(self):
        return f"{self.project.name} - v{self.version}"


class DiscoveredFile(models.Model):
    package = models.ForeignKey(
        TestPackage,
        on_delete=models.CASCADE,
        related_name="discovered_files",
    )

    relative_path = models.CharField(
        max_length=1000,
    )

    filename = models.CharField(
        max_length=255,
    )

    extension = models.CharField(
        max_length=50,
        blank=True,
    )

    size = models.BigIntegerField(
        default=0,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["package", "relative_path"],
                name="unique_discovered_file_per_package",
            )
        ]

        ordering = ["relative_path"]

    def __str__(self):
        return self.relative_path
    
class CompatibilityAnalysis(models.Model):
    class Status(models.TextChoices):
        SUPPORTED = "supported", "Supported"
        PARTIALLY_SUPPORTED = "partially_supported", "Partially Supported"
        UNSUPPORTED = "unsupported", "Unsupported"

    package = models.OneToOneField(
        TestPackage,
        on_delete=models.CASCADE,
        related_name="compatibility_analysis",
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
    )

    python_file_count = models.PositiveIntegerField(
        default=0,
    )

    analyzed_file_count = models.PositiveIntegerField(
        default=0,
    )

    parse_error_count = models.PositiveIntegerField(
        default=0,
    )

    selenium_detected = models.BooleanField(
        default=False,
    )

    pytest_detected = models.BooleanField(
        default=False,
    )

    unittest_detected = models.BooleanField(
        default=False,
    )

    browsers = models.JSONField(
        default=list,
    )

    required_environment_variables = models.JSONField(
        default=list,
    )

    files_with_assertions = models.PositiveIntegerField(
        default=0,
    )

    analyzer_version = models.CharField(
        max_length=20,
        default="1.0",
    )

    analyzed_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return (
            f"{self.package} compatibility: "
            f"{self.status}"
        )


class FileCompatibilityResult(models.Model):
    class Reliability(models.TextChoices):
        HIGH = "high", "High"
        STRUCTURED = "structured", "Structured"
        LIMITED = "limited", "Limited"
        UNKNOWN = "unknown", "Unknown"

    discovered_file = models.OneToOneField(
        DiscoveredFile,
        on_delete=models.CASCADE,
        related_name="compatibility_result",
    )

    language = models.CharField(
        max_length=50,
        default="python",
    )

    framework = models.CharField(
        max_length=100,
        blank=True,
    )

    parse_success = models.BooleanField(
        default=True,
    )

    parse_error = models.TextField(
        blank=True,
    )

    uses_selenium = models.BooleanField(
        default=False,
    )

    uses_pytest = models.BooleanField(
        default=False,
    )

    uses_unittest = models.BooleanField(
        default=False,
    )

    browsers = models.JSONField(
        default=list,
    )

    assertions_detected = models.PositiveIntegerField(
        default=0,
    )

    environment_variables = models.JSONField(
        default=list,
    )

    test_functions = models.JSONField(
        default=list,
    )

    result_reliability = models.CharField(
        max_length=20,
        choices=Reliability.choices,
        default=Reliability.UNKNOWN,
    )

    analyzed_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return self.discovered_file.relative_path