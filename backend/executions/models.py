from django.db import models

from projects.models import (
    DiscoveredFile,
    TestPackage,
)


class TestRun(models.Model):
    class SelectionType(models.TextChoices):
        FILE = "file", "File"
        FOLDER = "folder", "Folder"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        PREPARING = "preparing", "Preparing"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    package = models.ForeignKey(
        TestPackage,
        on_delete=models.PROTECT,
        related_name="test_runs",
    )

    selection_type = models.CharField(
        max_length=20,
        choices=SelectionType.choices,
    )

    selected_path = models.CharField(
        max_length=1000,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.QUEUED,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return f"TestRun #{self.id} - {self.status}"


class TestRunFile(models.Model):
    test_run = models.ForeignKey(
        TestRun,
        on_delete=models.CASCADE,
        related_name="selected_files",
    )

    discovered_file = models.ForeignKey(
        DiscoveredFile,
        on_delete=models.PROTECT,
        related_name="test_run_selections",
    )

    execution_order = models.PositiveIntegerField()

    class Meta:
        ordering = ["execution_order"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "test_run",
                    "discovered_file",
                ],
                name="unique_file_per_test_run",
            ),

            models.UniqueConstraint(
                fields=[
                    "test_run",
                    "execution_order",
                ],
                name="unique_execution_order_per_test_run",
            ),
        ]

    def __str__(self):
        return (
            f"{self.test_run} - "
            f"{self.discovered_file.relative_path}"
        )


class RunAttempt(models.Model):
    class Status(models.TextChoices):
        PREPARING = "preparing", "Preparing"
        READY = "ready", "Ready"
        PREPARATION_FAILED = (
            "preparation_failed",
            "Preparation Failed",
        )
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        EXECUTION_FAILED = (
            "execution_failed",
            "Execution Failed",
        )

    test_run = models.ForeignKey(
        TestRun,
        on_delete=models.CASCADE,
        related_name="attempts",
    )

    attempt_number = models.PositiveIntegerField()

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PREPARING,
    )

    # Temporary local execution workspace.
    workspace_path = models.CharField(
        max_length=1000,
        blank=True,
    )

    # Path relative to the extracted ZIP.
    #
    # Example:
    # crptica/crptica
    #
    # This is based on the folder containing
    # requirements.txt.
    project_root = models.CharField(
        max_length=1000,
        blank=True,
    )

    preparation_error = models.TextField(
        blank=True,
    )

    workspace_prepared_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    finished_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = [
            "test_run",
            "attempt_number",
        ]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "test_run",
                    "attempt_number",
                ],
                name="unique_attempt_number_per_test_run",
            )
        ]

    def __str__(self):
        return (
            f"TestRun #{self.test_run_id} "
            f"- Attempt #{self.attempt_number}"
        )
        
        
# ============================================================
# ATTEMPT STEP
# ============================================================


class AttemptStep(models.Model):
    """
    One operational stage inside a RunAttempt.

    Examples:
        - dependency installation
        - container setup
        - execution of one selected file
        - artifact collection
        - cleanup

    This lets us distinguish:
        "the test failed"
    from:
        "TestRun infrastructure failed before/during execution"
    """

    class StepType(models.TextChoices):
        CONTAINER_SETUP = "container_setup", "Container Setup"
        DEPENDENCY_INSTALL = "dependency_install", "Dependency Install"
        FILE_EXECUTION = "file_execution", "File Execution"
        ARTIFACT_COLLECTION = "artifact_collection", "Artifact Collection"
        CLEANUP = "cleanup", "Cleanup"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        TIMED_OUT = "timed_out", "Timed Out"
        SKIPPED = "skipped", "Skipped"

    run_attempt = models.ForeignKey(
        "RunAttempt",
        on_delete=models.CASCADE,
        related_name="steps",
    )

    sequence = models.PositiveIntegerField()

    step_type = models.CharField(
        max_length=40,
        choices=StepType.choices,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    # Example:
    # ["python", "agency/login.py"]
    #
    # We store argv rather than only:
    # "python agency/login.py"
    #
    # because argv preserves exactly what was passed to the process.
    command_argv = models.JSONField(
        default=list,
        blank=True,
    )

    working_directory = models.TextField(
        blank=True,
    )

    exit_code = models.IntegerField(
        null=True,
        blank=True,
    )

    timed_out = models.BooleanField(
        default=False,
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    finished_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    duration_ms = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    error_summary = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["sequence"]

        constraints = [
            models.UniqueConstraint(
                fields=["run_attempt", "sequence"],
                name="unique_attempt_step_sequence",
            ),
        ]

        indexes = [
            models.Index(
                fields=["run_attempt", "step_type"],
            ),
            models.Index(
                fields=["run_attempt", "status"],
            ),
        ]

    def __str__(self):
        return (
            f"Attempt {self.run_attempt_id} "
            f"Step {self.sequence} - {self.step_type}"
        )


# ============================================================
# TEST FILE RESULT
# ============================================================


class TestFileResult(models.Model):
    """
    Result of attempting to execute one TestRunFile
    during one RunAttempt.

    Execution status and test outcome are deliberately separate.

    Example:

        Python executed correctly,
        pytest finished,
        assertion failed.

        execution_status = COMPLETED
        outcome = FAILED

    versus:

        Docker killed the process.

        execution_status = ERROR
        outcome = UNKNOWN
    """

    class ExecutionStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        ERROR = "error", "Error"
        SKIPPED = "skipped", "Skipped"

    class Outcome(models.TextChoices):
        UNKNOWN = "unknown", "Unknown"
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    run_attempt = models.ForeignKey(
        "RunAttempt",
        on_delete=models.CASCADE,
        related_name="file_results",
    )

    test_run_file = models.ForeignKey(
        "TestRunFile",
        on_delete=models.PROTECT,
        related_name="attempt_results",
    )

    attempt_step = models.OneToOneField(
        "AttemptStep",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="file_result",
    )

    execution_order = models.PositiveIntegerField()

    execution_status = models.CharField(
        max_length=20,
        choices=ExecutionStatus.choices,
        default=ExecutionStatus.PENDING,
    )

    outcome = models.CharField(
        max_length=20,
        choices=Outcome.choices,
        default=Outcome.UNKNOWN,
    )

    process_exit_code = models.IntegerField(
        null=True,
        blank=True,
    )

    timed_out = models.BooleanField(
        default=False,
    )

    # True when different evidence sources contradict each other.
    #
    # Example:
    # process exit code = 0
    # pytest report = 1 failed
    evidence_conflict = models.BooleanField(
        default=False,
    )

    # Explains which evidence was ultimately used
    # when determining the result.
    #
    # Examples:
    # pytest_report
    # process_exit
    # container_failure
    # timeout
    # insufficient_evidence
    result_basis = models.CharField(
        max_length=100,
        blank=True,
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    finished_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    duration_ms = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["execution_order"]

        constraints = [
            models.UniqueConstraint(
                fields=["run_attempt", "test_run_file"],
                name="unique_result_per_attempt_file",
            ),
            models.UniqueConstraint(
                fields=["run_attempt", "execution_order"],
                name="unique_result_execution_order",
            ),
        ]

        indexes = [
            models.Index(
                fields=["run_attempt", "outcome"],
            ),
            models.Index(
                fields=["run_attempt", "execution_status"],
            ),
        ]

    def __str__(self):
        return (
            f"Attempt {self.run_attempt_id} "
            f"File {self.test_run_file_id} "
            f"- {self.outcome}"
        )


# ============================================================
# TEST CASE RESULT
# ============================================================


class TestCaseResult(models.Model):
    """
    Individual test case result discovered inside a selected file.

    Example pytest node ID:

        tests/test_login.py::TestLogin::test_valid_login

    One TestFileResult can contain multiple TestCaseResults.
    """

    class Status(models.TextChoices):
        UNKNOWN = "unknown", "Unknown"
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"
        ERROR = "error", "Error"
        SKIPPED = "skipped", "Skipped"
        XFAILED = "xfailed", "Expected Failure"
        XPASSED = "xpassed", "Unexpected Pass"

    file_result = models.ForeignKey(
        "TestFileResult",
        on_delete=models.CASCADE,
        related_name="test_cases",
    )

    node_id = models.TextField(
        blank=True,
    )

    name = models.CharField(
        max_length=500,
    )

    class_name = models.CharField(
        max_length=500,
        blank=True,
    )

    # pytest / unittest / future runner
    framework = models.CharField(
        max_length=50,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNKNOWN,
    )

    duration_ms = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["file_result", "status"],
            ),
        ]

    def __str__(self):
        return f"{self.name} - {self.status}"


# ============================================================
# ARTIFACT
# ============================================================


class Artifact(models.Model):
    """
    Persistent file produced or captured during execution.

    Important:
    This row stores metadata/reference only.

    The actual large file lives in persistent evidence storage.

    Examples:
        stdout.log
        stderr.log
        pytest.xml
        screenshot.png
        browser-console.json
        resource-samples.jsonl
        events.jsonl
    """

    class ArtifactType(models.TextChoices):
        STDOUT = "stdout", "Stdout"
        STDERR = "stderr", "Stderr"

        SCREENSHOT = "screenshot", "Screenshot"
        VIDEO = "video", "Video"

        LOG = "log", "Log"

        FRAMEWORK_REPORT = (
            "framework_report",
            "Framework Report",
        )

        EVENT_STREAM = (
            "event_stream",
            "Event Stream",
        )

        ENVIRONMENT_REPORT = (
            "environment_report",
            "Environment Report",
        )

        RESOURCE_REPORT = (
            "resource_report",
            "Resource Report",
        )

        NETWORK_REPORT = (
            "network_report",
            "Network Report",
        )

        PAGE_SOURCE = (
            "page_source",
            "Page Source",
        )

        OTHER = "other", "Other"

    run_attempt = models.ForeignKey(
        "RunAttempt",
        on_delete=models.CASCADE,
        related_name="artifacts",
    )

    step = models.ForeignKey(
        "AttemptStep",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="artifacts",
    )

    file_result = models.ForeignKey(
        "TestFileResult",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="artifacts",
    )

    test_case_result = models.ForeignKey(
        "TestCaseResult",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="artifacts",
    )

    artifact_type = models.CharField(
        max_length=40,
        choices=ArtifactType.choices,
    )

    filename = models.CharField(
        max_length=255,
    )

    # For now:
    # local
    #
    # Later this can become:
    # s3
    # minio
    # azure
    storage_backend = models.CharField(
        max_length=30,
        default="local",
    )

    # Example:
    #
    # execution_evidence/
    # attempt_42/
    # files/
    # 001_login/
    # stderr.log
    storage_path = models.TextField()

    mime_type = models.CharField(
        max_length=150,
        blank=True,
    )

    size_bytes = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    # Integrity verification for the evidence file.
    sha256 = models.CharField(
        max_length=64,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["run_attempt", "artifact_type"],
            ),
            models.Index(
                fields=["file_result", "artifact_type"],
            ),
        ]

    def __str__(self):
        return f"{self.artifact_type}: {self.filename}"


# ============================================================
# EXECUTION EVIDENCE
# ============================================================


class ExecutionEvidence(models.Model):
    """
    Structured raw observations captured during execution.

    This is intentionally generic.

    We DO NOT create separate database columns for every possible
    Selenium / Docker / pytest / browser / OS signal.

    Instead:

        layer
        producer
        event_type
        payload

    describe the observation.

    This makes the evidence system extensible without constant
    database migrations.
    """

    class Layer(models.TextChoices):
        CONTAINER = "container", "Container"
        PROCESS = "process", "Process"

        STDOUT_STDERR = (
            "stdout_stderr",
            "Stdout / Stderr",
        )

        TEST_RUNNER = (
            "test_runner",
            "Test Runner",
        )

        TEST_CASE = (
            "test_case",
            "Individual Test",
        )

        EXCEPTION = (
            "exception",
            "Exception",
        )

        ENVIRONMENT = (
            "environment",
            "Environment",
        )

        DEPENDENCY = (
            "dependency",
            "Dependency",
        )

        RESOURCE = (
            "resource",
            "Resource",
        )

        BROWSER = (
            "browser",
            "Browser",
        )

        BROWSER_AUTOMATION = (
            "browser_automation",
            "Browser Automation",
        )

        NETWORK = (
            "network",
            "Network",
        )

        ARTIFACT = (
            "artifact",
            "Artifact",
        )

        TIMING = (
            "timing",
            "Timing",
        )

        INPUT = (
            "input",
            "Input Integrity",
        )

    class Producer(models.TextChoices):
        ORCHESTRATOR = (
            "orchestrator",
            "TestRun Orchestrator",
        )

        DOCKER = (
            "docker",
            "Docker",
        )

        RUNNER = (
            "runner",
            "Container Runner",
        )

        PYTHON = (
            "python",
            "Python Runtime",
        )

        PYTEST = (
            "pytest",
            "Pytest",
        )

        UNITTEST = (
            "unittest",
            "Unittest",
        )

        SELENIUM = (
            "selenium",
            "Selenium",
        )

        BROWSER = (
            "browser",
            "Browser",
        )

        FILESYSTEM = (
            "filesystem",
            "Filesystem",
        )

        PIP = (
            "pip",
            "Pip",
        )

        SYSTEM = (
            "system",
            "Operating System",
        )

        OTHER = (
            "other",
            "Other",
        )

    run_attempt = models.ForeignKey(
        "RunAttempt",
        on_delete=models.CASCADE,
        related_name="evidence_records",
    )

    step = models.ForeignKey(
        "AttemptStep",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="evidence_records",
    )

    file_result = models.ForeignKey(
        "TestFileResult",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="evidence_records",
    )

    test_case_result = models.ForeignKey(
        "TestCaseResult",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="evidence_records",
    )

    artifact = models.ForeignKey(
        "Artifact",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="evidence_records",
    )

    layer = models.CharField(
        max_length=40,
        choices=Layer.choices,
    )

    producer = models.CharField(
        max_length=30,
        choices=Producer.choices,
    )

    # Examples:
    #
    # container_started
    # container_exit
    # container_oom
    #
    # process_started
    # process_exit
    #
    # pytest_summary
    # test_case_finished
    #
    # exception_captured
    #
    # browser_state
    # browser_console_errors
    #
    # resource_summary
    #
    # environment_snapshot
    #
    # input_file_integrity
    event_type = models.CharField(
        max_length=100,
    )

    # Structured factual observation.
    #
    # Do not put diagnosis/confidence here.
    payload = models.JSONField(
        default=dict,
    )

    # When the underlying event actually happened.
    captured_at = models.DateTimeField()

    # When Django persisted the observation.
    recorded_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["captured_at", "id"]

        indexes = [
            models.Index(
                fields=["run_attempt", "layer"],
            ),
            models.Index(
                fields=["file_result", "layer"],
            ),
            models.Index(
                fields=["run_attempt", "event_type"],
            ),
            models.Index(
                fields=["captured_at"],
            ),
        ]

    def __str__(self):
        return (
            f"{self.layer} / "
            f"{self.event_type} / "
            f"Attempt {self.run_attempt_id}"
        )
        