from __future__ import annotations

import logging
import re
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from executions.models import RunAttempt, TestRun, TestRunFile
from projects.models import DiscoveredFile
from projects.services.requirements_service import analyze_package_requirements


logger = logging.getLogger(__name__)


MAX_FILE_COUNT = 5000
MAX_SINGLE_FILE_SIZE = 50 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_SIZE = 200 * 1024 * 1024

COPY_CHUNK_SIZE = 1024 * 1024


class RunAttemptError(Exception):
    """Base exception for RunAttempt preparation."""


class TestRunNotAccessibleError(RunAttemptError):
    """TestRun does not exist inside the active project."""


class RunAttemptPreparationError(RunAttemptError):
    """Workspace preparation could not be completed."""


def get_test_run_for_project(
    *,
    test_run_id: int,
    project_id: int,
) -> TestRun:
    """
    Fetch a TestRun only when its package belongs to the currently
    unlocked project.

    We intentionally do not accept a package_id/project_id from the API.
    project_id comes from the Django session.
    """

    try:
        return (
            TestRun.objects
            .select_related(
                "package",
                "package__project",
            )
            .get(
                id=test_run_id,
                package__project_id=project_id,
            )
        )
    except TestRun.DoesNotExist as exc:
        raise TestRunNotAccessibleError(
            "TestRun was not found in the active project."
        ) from exc


def create_run_attempt_record(
    *,
    test_run: TestRun,
) -> RunAttempt:
    """
    Allocate the next attempt number safely.

    Important:
    select_for_update() locks the TestRun row while we calculate
    the next attempt number.

    This prevents:

        Request A -> sees max attempt 2
        Request B -> sees max attempt 2

        both try to create attempt 3

    Instead:

        A locks TestRun
        A creates attempt 3
        A commits

        B obtains lock
        B now sees attempt 3
        B creates attempt 4
    """

    with transaction.atomic():
        locked_test_run = (
            TestRun.objects
            .select_for_update()
            .get(id=test_run.id)
        )

        current_max = (
            RunAttempt.objects
            .filter(test_run=locked_test_run)
            .aggregate(max_number=Max("attempt_number"))
            ["max_number"]
        )

        next_attempt_number = (current_max or 0) + 1

        attempt = RunAttempt.objects.create(
            test_run=locked_test_run,
            attempt_number=next_attempt_number,
            status=RunAttempt.Status.PREPARING,
        )

        # TestRun.status acts as a current/summary state.
        # The immutable request itself remains unchanged.
        locked_test_run.status = "preparing"
        locked_test_run.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        return attempt


def build_execution_plan(
    *,
    test_run: TestRun,
) -> list[dict]:
    """
    Return the frozen execution plan stored in TestRunFile.

    We never resolve the folder again here.
    """

    test_run_files = (
        TestRunFile.objects
        .filter(test_run=test_run)
        .select_related("discovered_file")
        .order_by("execution_order")
    )

    return [
        {
            "execution_order": item.execution_order,
            "discovered_file_id": item.discovered_file_id,
            "relative_path": item.discovered_file.relative_path,
            "filename": item.discovered_file.filename,
        }
        for item in test_run_files
    ]


def _normalise_zip_path(raw_name: str) -> PurePosixPath:
    """
    Convert ZIP member names into one canonical path representation.

    ZIP paths should conceptually use '/' even when the ZIP was created
    on Windows.
    """

    if "\x00" in raw_name:
        raise RunAttemptPreparationError(
            "ZIP contains a path with a null byte."
        )

    normalised_name = raw_name.replace("\\", "/")

    # PurePosixPath does not consider C:/something an absolute POSIX path,
    # therefore Windows drive paths need an explicit check.
    if re.match(r"^[A-Za-z]:", normalised_name):
        raise RunAttemptPreparationError(
            f"ZIP contains an absolute Windows path: {raw_name}"
        )

    path = PurePosixPath(normalised_name)

    if path.is_absolute():
        raise RunAttemptPreparationError(
            f"ZIP contains an absolute path: {raw_name}"
        )

    if ".." in path.parts:
        raise RunAttemptPreparationError(
            f"ZIP contains an unsafe parent path: {raw_name}"
        )

    return path


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    """
    Detect Unix-style symbolic links stored in ZIP metadata.
    """

    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def _resolve_workspace_target(
    *,
    workspace: Path,
    relative_path: PurePosixPath,
) -> Path:
    """
    Convert an archive path into a real host filesystem path and prove
    that the result still lives under the RunAttempt workspace.
    """

    workspace_resolved = workspace.resolve()

    target = (
        workspace
        .joinpath(*relative_path.parts)
        .resolve()
    )

    try:
        target.relative_to(workspace_resolved)
    except ValueError as exc:
        raise RunAttemptPreparationError(
            f"ZIP path escapes workspace: {relative_path.as_posix()}"
        ) from exc

    return target


def safe_extract_package(
    *,
    package,
    workspace: Path,
) -> None:
    """
    Safely extract the COMPLETE TestPackage into the RunAttempt workspace.

    We deliberately do NOT use:

        archive.extractall(...)

    because extraction policy should remain under our control.

    Security checks are repeated here even though upload validation
    already happened. This is defense in depth.
    """

    total_declared_size = 0
    total_written_size = 0
    file_count = 0

    # Important on Windows:
    #
    # A ZIP containing:
    #   Tests/Login.py
    #   tests/login.py
    #
    # can map to the same effective path on a case-insensitive filesystem.
    seen_targets: set[str] = set()

    package.file.open("rb")

    try:
        with zipfile.ZipFile(package.file, "r") as archive:
            infos = archive.infolist()

            for info in infos:
                path = _normalise_zip_path(info.filename)

                if not path.parts:
                    continue

                if _is_zip_symlink(info):
                    raise RunAttemptPreparationError(
                        f"Symbolic links are not allowed: {info.filename}"
                    )

                if info.is_dir():
                    target_directory = _resolve_workspace_target(
                        workspace=workspace,
                        relative_path=path,
                    )

                    target_directory.mkdir(
                        parents=True,
                        exist_ok=True,
                    )

                    continue

                file_count += 1

                if file_count > MAX_FILE_COUNT:
                    raise RunAttemptPreparationError(
                        f"ZIP exceeds maximum file count of "
                        f"{MAX_FILE_COUNT}."
                    )

                if info.file_size > MAX_SINGLE_FILE_SIZE:
                    raise RunAttemptPreparationError(
                        f"File exceeds maximum allowed size: "
                        f"{info.filename}"
                    )

                total_declared_size += info.file_size

                if total_declared_size > MAX_TOTAL_UNCOMPRESSED_SIZE:
                    raise RunAttemptPreparationError(
                        "ZIP exceeds maximum total uncompressed size."
                    )

                target = _resolve_workspace_target(
                    workspace=workspace,
                    relative_path=path,
                )

                target_key = str(target).casefold()

                if target_key in seen_targets:
                    raise RunAttemptPreparationError(
                        "ZIP contains duplicate or case-colliding paths: "
                        f"{info.filename}"
                    )

                seen_targets.add(target_key)

                target.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                current_file_size = 0

                with archive.open(info, "r") as source:
                    # "xb" means fail rather than silently overwrite
                    # an already-existing target.
                    with target.open("xb") as destination:
                        while True:
                            chunk = source.read(COPY_CHUNK_SIZE)

                            if not chunk:
                                break

                            current_file_size += len(chunk)
                            total_written_size += len(chunk)

                            if current_file_size > MAX_SINGLE_FILE_SIZE:
                                raise RunAttemptPreparationError(
                                    "Extracted file exceeded maximum "
                                    f"allowed size: {info.filename}"
                                )

                            if (
                                total_written_size
                                > MAX_TOTAL_UNCOMPRESSED_SIZE
                            ):
                                raise RunAttemptPreparationError(
                                    "Extracted ZIP exceeded maximum "
                                    "total uncompressed size."
                                )

                            destination.write(chunk)

    except zipfile.BadZipFile as exc:
        raise RunAttemptPreparationError(
            "Stored package is no longer a valid ZIP file."
        ) from exc

    finally:
        package.file.close()


def determine_requirements_path(
    *,
    package,
) -> str:
    """
    Find the requirements.txt metadata belonging to the package.

    The requirements analysis service is responsible for validating
    the contents. This function only determines the relative path so
    we can calculate project_root.

    For the current MVP we require an unambiguous requirements.txt.

    Multi-root/multi-requirements repositories would need a separate
    project-root selection concept later.
    """

    matches = list(
        DiscoveredFile.objects
        .filter(
            package=package,
            filename__iexact="requirements.txt",
        )
        .order_by("relative_path")
        .values_list("relative_path", flat=True)
    )

    if not matches:
        raise RunAttemptPreparationError(
            "Package does not contain requirements.txt."
        )

    if len(matches) > 1:
        raise RunAttemptPreparationError(
            "Package contains multiple requirements.txt files. "
            "Project root is ambiguous."
        )

    return matches[0]


def derive_project_root(
    *,
    requirements_path: str,
) -> str:
    """
    requirements:
        crptica/crptica/requirements.txt

    project root:
        crptica/crptica

    Root-level requirements.txt produces:
        .
    """

    requirements = _normalise_zip_path(requirements_path)

    parent = requirements.parent

    if str(parent) in ("", "."):
        return "."

    return parent.as_posix()


def verify_execution_plan(
    *,
    test_run: TestRun,
    workspace: Path,
) -> list[dict]:
    """
    Verify the exact frozen TestRunFile plan against the extracted
    physical workspace.

    We do NOT discover files again and we do NOT recalculate folder
    contents.
    """

    rows = (
        TestRunFile.objects
        .filter(test_run=test_run)
        .select_related("discovered_file")
        .order_by("execution_order")
    )

    if not rows.exists():
        raise RunAttemptPreparationError(
            "TestRun has no execution plan."
        )

    execution_plan = []

    for row in rows:
        discovered_file = row.discovered_file

        relative_path = _normalise_zip_path(
            discovered_file.relative_path
        )

        if relative_path.suffix.lower() != ".py":
            raise RunAttemptPreparationError(
                "Execution plan contains a non-Python file: "
                f"{discovered_file.relative_path}"
            )

        physical_file = _resolve_workspace_target(
            workspace=workspace,
            relative_path=relative_path,
        )

        if not physical_file.is_file():
            raise RunAttemptPreparationError(
                "Selected execution file was not found after extraction: "
                f"{discovered_file.relative_path}"
            )

        # This also helps catch the unusual case where the stored ZIP
        # was modified after upload while DiscoveredFile metadata stayed
        # unchanged.
        actual_size = physical_file.stat().st_size

        if actual_size != discovered_file.size:
            raise RunAttemptPreparationError(
                "Extracted file size does not match uploaded metadata: "
                f"{discovered_file.relative_path}"
            )

        execution_plan.append(
            {
                "execution_order": row.execution_order,
                "discovered_file_id": discovered_file.id,
                "relative_path": discovered_file.relative_path,
                "filename": discovered_file.filename,
            }
        )

    return execution_plan


def _mark_preparation_failed(
    *,
    attempt: RunAttempt,
    error: Exception,
) -> RunAttempt:
    """
    Persist preparation failure without deleting the RunAttempt history.
    """

    attempt.status = RunAttempt.Status.PREPARATION_FAILED
    attempt.preparation_error = str(error)

    attempt.save(
        update_fields=[
            "status",
            "preparation_error",
            "updated_at",
        ]
    )

    TestRun.objects.filter(
        id=attempt.test_run_id
    ).update(
        status="failed",
        updated_at=timezone.now(),
    )

    return attempt


def prepare_run_attempt(
    *,
    test_run_id: int,
    project_id: int,
) -> tuple[RunAttempt, list[dict]]:
    """
    Create and prepare one RunAttempt.

    This function does NOT:
    - install dependencies
    - run Python
    - start Selenium
    - create Docker containers
    - execute the TestRun
    """

    test_run = get_test_run_for_project(
        test_run_id=test_run_id,
        project_id=project_id,
    )

    attempt = create_run_attempt_record(
        test_run=test_run,
    )

    # Refresh so test_run/package references are consistent after the
    # transaction that created the attempt.
    test_run = (
        TestRun.objects
        .select_related("package")
        .get(id=test_run.id)
    )

    attempt_root = (
        Path(settings.RUN_ATTEMPT_ROOT)
        / str(attempt.id)
    )

    workspace = attempt_root / "workspace"

    try:
        # Fail instead of silently reusing an old workspace.
        workspace.mkdir(
            parents=True,
            exist_ok=False,
        )

        # IMPORTANT:
        #
        # We call the Python service directly.
        # We do NOT make an HTTP request to our own requirements API.
        #
        # We don't depend on the service's response shape here.
        # If it raises because requirements are invalid, preparation fails.
        analyze_package_requirements(
        project_id=project_id,
        package_id=test_run.package_id,
        )

        requirements_path = determine_requirements_path(
            package=test_run.package,
        )

        project_root = derive_project_root(
            requirements_path=requirements_path,
        )

        safe_extract_package(
            package=test_run.package,
            workspace=workspace,
        )

        execution_plan = verify_execution_plan(
            test_run=test_run,
            workspace=workspace,
        )

        attempt.workspace_path = str(
            workspace.resolve()
        )

        attempt.project_root = project_root

        attempt.workspace_prepared_at = timezone.now()

        # Intentionally remains PREPARING.
        #
        # Later Docker/dependency/runtime preparation will eventually
        # transition it to READY.
        attempt.status = RunAttempt.Status.PREPARING

        attempt.save(
            update_fields=[
                "workspace_path",
                "project_root",
                "workspace_prepared_at",
                "status",
                "updated_at",
            ]
        )

        return attempt, execution_plan

    except Exception as exc:
        logger.exception(
            "RunAttempt %s preparation failed",
            attempt.id,
        )

        # Delete only this attempt's temporary filesystem.
        # The database RunAttempt itself is preserved.
        if attempt_root.exists():
            shutil.rmtree(
                attempt_root,
                ignore_errors=True,
            )

        _mark_preparation_failed(
            attempt=attempt,
            error=exc,
        )

        # The exact frozen plan can still be returned from the DB even
        # though workspace preparation failed.
        execution_plan = build_execution_plan(
            test_run=test_run,
        )

        return attempt, execution_plan