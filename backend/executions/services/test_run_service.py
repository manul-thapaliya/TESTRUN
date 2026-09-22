from django.db import transaction

from projects.models import TestPackage

from executions.models import (
    TestRun,
    TestRunFile,
)


class TestRunCreationError(Exception):
    pass


def resolve_file_selection(
    package,
    selected_path,
):
    """
    Resolve one exact runnable Python file.
    """

    try:
        discovered_file = (
            package.discovered_files.get(
                relative_path=selected_path
            )
        )

    except package.discovered_files.model.DoesNotExist:
        raise TestRunCreationError(
            f"File does not exist in the uploaded ZIP: {selected_path}"
        )

    if discovered_file.extension.lower() != ".py":
        raise TestRunCreationError(
            "Only Python (.py) files can currently be executed."
        )

    return [discovered_file]


def resolve_folder_selection(
    package,
    selected_path,
):
    """
    Resolve all Python files recursively inside
    the selected folder.
    """

    folder_prefix = (
        selected_path.rstrip("/") + "/"
    )

    files = list(
        package.discovered_files
        .filter(
            relative_path__startswith=folder_prefix,
            extension=".py",
        )
        .order_by("relative_path")
    )

    if not files:
        raise TestRunCreationError(
            (
                "The selected folder does not exist "
                "or does not contain runnable Python files."
            )
        )

    return files


@transaction.atomic
def create_test_run(
    project_id,
    package_id,
    selection_type,
    selected_path,
):
    """
    Validate the requested package/path and create
    a TestRun containing the exact files that should
    later be executed.
    """

    try:
        package = TestPackage.objects.get(
            id=package_id,
            project_id=project_id,
        )

    except TestPackage.DoesNotExist as exc:
        raise TestRunCreationError(
            "Test package was not found in the current project."
        ) from exc

    if selection_type == TestRun.SelectionType.FILE:
        selected_files = resolve_file_selection(
            package=package,
            selected_path=selected_path,
        )

    elif selection_type == TestRun.SelectionType.FOLDER:
        selected_files = resolve_folder_selection(
            package=package,
            selected_path=selected_path,
        )

    else:
        raise TestRunCreationError(
            "Invalid selection type."
        )

    test_run = TestRun.objects.create(
        package=package,
        selection_type=selection_type,
        selected_path=selected_path,
        status=TestRun.Status.QUEUED,
    )

    test_run_files = [
        TestRunFile(
            test_run=test_run,
            discovered_file=discovered_file,
            execution_order=index,
        )
        for index, discovered_file in enumerate(
            selected_files,
            start=1,
        )
    ]

    TestRunFile.objects.bulk_create(
        test_run_files
    )

    return test_run