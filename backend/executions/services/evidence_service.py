from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from executions.models import (
    Artifact,
    AttemptStep,
    ExecutionEvidence,
    RunAttempt,
    TestCaseResult,
    TestFileResult,
    TestRunFile,
)


class EvidenceIntegrityError(Exception):
    """
    Raised when evidence/result objects from different
    RunAttempts/TestRuns are incorrectly mixed together.
    """


class EvidenceStorageError(Exception):
    """
    Raised when an evidence artifact cannot be safely persisted.
    """


# ============================================================
# INTERNAL VALIDATION HELPERS
# ============================================================


def _validate_related_objects(
    *,
    run_attempt: RunAttempt,
    step: AttemptStep | None = None,
    file_result: TestFileResult | None = None,
    test_case_result: TestCaseResult | None = None,
    artifact: Artifact | None = None,
) -> None:
    """
    Prevent evidence from accidentally being attached to objects
    belonging to a different RunAttempt.
    """

    if step is not None:
        if step.run_attempt_id != run_attempt.id:
            raise EvidenceIntegrityError(
                "AttemptStep does not belong to this RunAttempt."
            )

    if file_result is not None:
        if file_result.run_attempt_id != run_attempt.id:
            raise EvidenceIntegrityError(
                "TestFileResult does not belong to this RunAttempt."
            )

    if test_case_result is not None:
        if file_result is not None:
            if test_case_result.file_result_id != file_result.id:
                raise EvidenceIntegrityError(
                    "TestCaseResult does not belong to this TestFileResult."
                )

        if test_case_result.file_result.run_attempt_id != run_attempt.id:
            raise EvidenceIntegrityError(
                "TestCaseResult does not belong to this RunAttempt."
            )

    if artifact is not None:
        if artifact.run_attempt_id != run_attempt.id:
            raise EvidenceIntegrityError(
                "Artifact does not belong to this RunAttempt."
            )


def _safe_filename(filename: str) -> str:
    """
    Artifacts must never be allowed to escape their evidence directory.

    Reject:
        ../file.txt
        folder/file.txt
        folder\\file.txt
        null bytes
    """

    if not filename:
        raise EvidenceStorageError("Artifact filename cannot be empty.")

    if "\x00" in filename:
        raise EvidenceStorageError(
            "Artifact filename contains a null byte."
        )

    if "/" in filename or "\\" in filename:
        raise EvidenceStorageError(
            "Artifact filename must not contain path separators."
        )

    if filename in {".", ".."}:
        raise EvidenceStorageError(
            "Invalid artifact filename."
        )

    return filename


def get_attempt_evidence_root(
    run_attempt: RunAttempt,
) -> Path:
    """
    Persistent storage location for one RunAttempt.

    Example:

        backend/media/execution_evidence/attempt_42/
    """

    root = Path(settings.RUN_EVIDENCE_ROOT)

    attempt_root = root / f"attempt_{run_attempt.id}"

    attempt_root.mkdir(
        parents=True,
        exist_ok=True,
    )

    return attempt_root


def _get_artifact_directory(
    *,
    run_attempt: RunAttempt,
    step: AttemptStep | None = None,
    file_result: TestFileResult | None = None,
    test_case_result: TestCaseResult | None = None,
) -> Path:
    """
    Determine where an artifact should physically live.
    """

    attempt_root = get_attempt_evidence_root(
        run_attempt
    )

    if test_case_result is not None:
        file_result = test_case_result.file_result

        directory = (
            attempt_root
            / "files"
            / (
                f"{file_result.execution_order:03d}_"
                f"file_{file_result.test_run_file_id}"
            )
            / "test_cases"
            / f"case_{test_case_result.id}"
        )

    elif file_result is not None:
        directory = (
            attempt_root
            / "files"
            / (
                f"{file_result.execution_order:03d}_"
                f"file_{file_result.test_run_file_id}"
            )
        )

    elif step is not None:
        directory = (
            attempt_root
            / "steps"
            / (
                f"{step.sequence:03d}_"
                f"{step.step_type}"
            )
        )

    else:
        directory = (
            attempt_root
            / "attempt"
        )

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    return directory


# ============================================================
# ATTEMPT STEP
# ============================================================


@transaction.atomic
def create_attempt_step(
    *,
    run_attempt: RunAttempt,
    step_type: str,
    command_argv: list[str] | None = None,
    working_directory: str = "",
) -> AttemptStep:
    """
    Create the next ordered execution step.

    The RunAttempt row is locked while determining the next
    sequence number so concurrent processes cannot create:

        Step #2
        Step #2

    at the same time.
    """

    locked_attempt = (
        RunAttempt.objects
        .select_for_update()
        .get(pk=run_attempt.pk)
    )

    current_max = (
        AttemptStep.objects
        .filter(run_attempt=locked_attempt)
        .aggregate(max_sequence=Max("sequence"))
        ["max_sequence"]
    )

    next_sequence = (
        1 if current_max is None
        else current_max + 1
    )

    step = AttemptStep.objects.create(
        run_attempt=locked_attempt,
        sequence=next_sequence,
        step_type=step_type,
        command_argv=command_argv or [],
        working_directory=working_directory,
    )

    return step


# ============================================================
# TEST FILE RESULT
# ============================================================


def create_file_result(
    *,
    run_attempt: RunAttempt,
    test_run_file: TestRunFile,
    attempt_step: AttemptStep | None = None,
) -> TestFileResult:
    """
    Create the execution result placeholder for one selected file.

    execution_order comes from the immutable TestRun execution plan.
    It is NOT supplied by Docker.
    """

    if test_run_file.test_run_id != run_attempt.test_run_id:
        raise EvidenceIntegrityError(
            "TestRunFile belongs to a different TestRun."
        )

    if attempt_step is not None:
        if attempt_step.run_attempt_id != run_attempt.id:
            raise EvidenceIntegrityError(
                "AttemptStep belongs to a different RunAttempt."
            )

    result = TestFileResult.objects.create(
        run_attempt=run_attempt,
        test_run_file=test_run_file,
        attempt_step=attempt_step,
        execution_order=test_run_file.execution_order,
    )

    return result


# ============================================================
# TEST CASE RESULT
# ============================================================


def create_test_case_result(
    *,
    file_result: TestFileResult,
    name: str,
    node_id: str = "",
    class_name: str = "",
    framework: str = "",
    status: str = TestCaseResult.Status.UNKNOWN,
    duration_ms: int | None = None,
) -> TestCaseResult:

    return TestCaseResult.objects.create(
        file_result=file_result,
        name=name,
        node_id=node_id,
        class_name=class_name,
        framework=framework,
        status=status,
        duration_ms=duration_ms,
    )


# ============================================================
# STRUCTURED RAW EVIDENCE
# ============================================================


def record_evidence(
    *,
    run_attempt: RunAttempt,
    layer: str,
    producer: str,
    event_type: str,
    payload: dict[str, Any],
    captured_at=None,
    step: AttemptStep | None = None,
    file_result: TestFileResult | None = None,
    test_case_result: TestCaseResult | None = None,
    artifact: Artifact | None = None,
) -> ExecutionEvidence:
    """
    Store one raw factual observation.

    Important:
    payload should describe WHAT WAS OBSERVED.

    Correct:
        {
            "exit_code": 1
        }

    Wrong:
        {
            "root_cause": "frontend bug",
            "confidence": 97
        }

    Root cause/confidence belongs to diagnosis later.
    """

    if not isinstance(payload, dict):
        raise EvidenceIntegrityError(
            "Evidence payload must be a dictionary."
        )

    if not event_type:
        raise EvidenceIntegrityError(
            "Evidence event_type cannot be empty."
        )

    _validate_related_objects(
        run_attempt=run_attempt,
        step=step,
        file_result=file_result,
        test_case_result=test_case_result,
        artifact=artifact,
    )

    return ExecutionEvidence.objects.create(
        run_attempt=run_attempt,
        step=step,
        file_result=file_result,
        test_case_result=test_case_result,
        artifact=artifact,
        layer=layer,
        producer=producer,
        event_type=event_type,
        payload=payload,
        captured_at=captured_at or timezone.now(),
    )


# ============================================================
# ARTIFACT STORAGE
# ============================================================


def store_artifact_bytes(
    *,
    run_attempt: RunAttempt,
    artifact_type: str,
    filename: str,
    content: bytes,
    mime_type: str = "",
    step: AttemptStep | None = None,
    file_result: TestFileResult | None = None,
    test_case_result: TestCaseResult | None = None,
) -> Artifact:
    """
    Persist a binary artifact safely.

    The file is written first using a temporary file and then
    atomically moved into its final location.

    PostgreSQL stores metadata/reference only.
    """

    _validate_related_objects(
        run_attempt=run_attempt,
        step=step,
        file_result=file_result,
        test_case_result=test_case_result,
    )

    safe_filename = _safe_filename(
        filename
    )

    directory = _get_artifact_directory(
        run_attempt=run_attempt,
        step=step,
        file_result=file_result,
        test_case_result=test_case_result,
    )

    unique_prefix = uuid.uuid4().hex[:12]

    physical_filename = (
        f"{unique_prefix}_{safe_filename}"
    )

    final_path = (
        directory / physical_filename
    )

    temporary_path = (
        directory
        / f".{physical_filename}.tmp"
    )

    try:
        with open(
            temporary_path,
            "xb",
        ) as file_handle:
            file_handle.write(content)

            file_handle.flush()

            os.fsync(
                file_handle.fileno()
            )

        os.replace(
            temporary_path,
            final_path,
        )

    except Exception as exc:
        try:
            temporary_path.unlink(
                missing_ok=True
            )
        except OSError:
            pass

        raise EvidenceStorageError(
            f"Failed to persist artifact: {exc}"
        ) from exc

    sha256 = hashlib.sha256(
        content
    ).hexdigest()

    size_bytes = len(content)

    evidence_root = Path(
        settings.RUN_EVIDENCE_ROOT
    )

    storage_path = (
        final_path
        .relative_to(evidence_root)
        .as_posix()
    )

    try:
        with transaction.atomic():
            artifact = Artifact.objects.create(
                run_attempt=run_attempt,
                step=step,
                file_result=file_result,
                test_case_result=test_case_result,
                artifact_type=artifact_type,
                filename=safe_filename,
                storage_backend="local",
                storage_path=storage_path,
                mime_type=mime_type,
                size_bytes=size_bytes,
                sha256=sha256,
            )

            record_evidence(
                run_attempt=run_attempt,
                step=step,
                file_result=file_result,
                test_case_result=test_case_result,
                artifact=artifact,
                layer=ExecutionEvidence.Layer.ARTIFACT,
                producer=ExecutionEvidence.Producer.FILESYSTEM,
                event_type="artifact_created",
                payload={
                    "artifact_id": artifact.id,
                    "artifact_type": artifact.artifact_type,
                    "filename": artifact.filename,
                    "storage_path": artifact.storage_path,
                    "size_bytes": artifact.size_bytes,
                    "sha256": artifact.sha256,
                },
            )

    except Exception:
        try:
            final_path.unlink(
                missing_ok=True
            )
        except OSError:
            pass

        raise

    return artifact


def store_text_artifact(
    *,
    run_attempt: RunAttempt,
    artifact_type: str,
    filename: str,
    content: str,
    mime_type: str = "text/plain",
    step: AttemptStep | None = None,
    file_result: TestFileResult | None = None,
    test_case_result: TestCaseResult | None = None,
) -> Artifact:
    """
    Convenience wrapper for logs/reports stored as text.
    """

    return store_artifact_bytes(
        run_attempt=run_attempt,
        artifact_type=artifact_type,
        filename=filename,
        content=content.encode(
            "utf-8",
            errors="replace",
        ),
        mime_type=mime_type,
        step=step,
        file_result=file_result,
        test_case_result=test_case_result,
    )


# ============================================================
# RESULT FINALIZATION
# ============================================================


def finalize_file_result(
    *,
    file_result: TestFileResult,
    execution_status: str,
    outcome: str,
    result_basis: str,
    process_exit_code: int | None = None,
    timed_out: bool = False,
    evidence_conflict: bool = False,
    duration_ms: int | None = None,
) -> TestFileResult:
    """
    Store the interpreted execution result.

    This does NOT create diagnosis.

    Example:

        execution_status = completed
        outcome = failed
        result_basis = pytest_report
    """

    file_result.execution_status = (
        execution_status
    )

    file_result.outcome = outcome

    file_result.result_basis = (
        result_basis
    )

    file_result.process_exit_code = (
        process_exit_code
    )

    file_result.timed_out = (
        timed_out
    )

    file_result.evidence_conflict = (
        evidence_conflict
    )

    if duration_ms is not None:
        file_result.duration_ms = (
            duration_ms
        )

    file_result.finished_at = (
        timezone.now()
    )

    file_result.save(
        update_fields=[
            "execution_status",
            "outcome",
            "result_basis",
            "process_exit_code",
            "timed_out",
            "evidence_conflict",
            "duration_ms",
            "finished_at",
            "updated_at",
        ]
    )

    return file_result