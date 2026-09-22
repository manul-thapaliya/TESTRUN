import stat
import zipfile
from pathlib import PurePosixPath

from django.db import transaction
from django.db.models import Max

from projects.models import (
    DiscoveredFile,
    Project,
    TestPackage,
)


MAX_FILE_COUNT = 5000
MAX_SINGLE_FILE_SIZE = 50 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_SIZE = 200 * 1024 * 1024


class InvalidPackageError(Exception):
    pass


def normalize_zip_path(path):
    """
    Normalize paths inside the ZIP and reject unsafe paths.
    """

    path = path.replace("\\", "/")

    if "\x00" in path:
        raise InvalidPackageError(
            "ZIP contains an invalid file path."
        )

    normalized = PurePosixPath(path)

    if normalized.is_absolute():
        raise InvalidPackageError(
            "ZIP contains an absolute file path."
        )

    if ".." in normalized.parts:
        raise InvalidPackageError(
            "ZIP contains an unsafe parent directory path."
        )

    return str(normalized)


def is_symlink(zip_info):
    """
    Check whether a ZIP entry represents a symbolic link.
    """

    mode = zip_info.external_attr >> 16

    return stat.S_ISLNK(mode)


def inspect_zip(uploaded_file):
    """
    Inspect the uploaded ZIP without extracting it.

    Checks:
    - Valid/safe paths
    - No symbolic links
    - Maximum file count
    - Maximum individual file size
    - Maximum total uncompressed size
    - requirements.txt must exist
    - requirements.txt must not be empty
    """

    uploaded_file.seek(0)

    discovered_files = []

    total_size = 0
    file_count = 0

    requirements_found = False
    valid_requirements_found = False

    try:
        with zipfile.ZipFile(uploaded_file, "r") as archive:
            entries = archive.infolist()

            for entry in entries:
                relative_path = normalize_zip_path(
                    entry.filename
                )

                # Ignore directory entries.
                if entry.is_dir():
                    continue

                # Do not allow symbolic links.
                if is_symlink(entry):
                    raise InvalidPackageError(
                        f"Symbolic links are not allowed: {relative_path}"
                    )

                file_count += 1

                # Protect against ZIPs containing huge numbers of files.
                if file_count > MAX_FILE_COUNT:
                    raise InvalidPackageError(
                        "ZIP contains too many files."
                    )

                # Protect against one extremely large file.
                if entry.file_size > MAX_SINGLE_FILE_SIZE:
                    raise InvalidPackageError(
                        f"File is too large: {relative_path}"
                    )

                total_size += entry.file_size

                # Protect against ZIP bombs / huge extracted size.
                if total_size > MAX_TOTAL_UNCOMPRESSED_SIZE:
                    raise InvalidPackageError(
                        "ZIP uncompressed size is too large."
                    )

                path = PurePosixPath(
                    relative_path
                )

                # ----------------------------------------
                # REQUIREMENTS.TXT VALIDATION
                # ----------------------------------------

                if path.name.lower() == "requirements.txt":
                    requirements_found = True

                    requirements_content = archive.read(
                        entry
                    )

                    try:
                        requirements_text = (
                            requirements_content.decode(
                                "utf-8"
                            )
                        )

                    except UnicodeDecodeError as exc:
                        raise InvalidPackageError(
                            "requirements.txt must be a valid UTF-8 text file."
                        ) from exc

                    # Ignore blank lines and comment-only lines.
                    meaningful_lines = [
                        line.strip()
                        for line in requirements_text.splitlines()
                        if line.strip()
                        and not line.strip().startswith("#")
                    ]

                    if meaningful_lines:
                        valid_requirements_found = True

                # ----------------------------------------
                # SAVE DISCOVERED FILE INFORMATION
                # ----------------------------------------

                discovered_files.append(
                    {
                        "relative_path": relative_path,
                        "filename": path.name,
                        "extension": path.suffix.lower(),
                        "size": entry.file_size,
                    }
                )

            # ----------------------------------------
            # FINAL REQUIREMENTS.TXT CHECK
            # ----------------------------------------

            if not requirements_found:
                raise InvalidPackageError(
                    "requirements.txt must be present in the uploaded ZIP to continue."
                )

            if not valid_requirements_found:
                raise InvalidPackageError(
                    "requirements.txt cannot be empty."
                )

    except zipfile.BadZipFile as exc:
        raise InvalidPackageError(
            "Invalid or corrupted ZIP archive."
        ) from exc

    finally:
        # Reset the uploaded file because Django will need
        # to read it again when saving the TestPackage.
        uploaded_file.seek(0)

    return discovered_files


@transaction.atomic
def create_test_package(
    project_id,
    uploaded_file,
):
    """
    Validate the ZIP first.

    Only create TestPackage and DiscoveredFile records
    if the ZIP passes all validation.
    """

    project = (
        Project.objects
        .select_for_update()
        .get(id=project_id)
    )

    # IMPORTANT:
    # Package is NOT created until inspect_zip succeeds.
    discovered_files = inspect_zip(
        uploaded_file
    )

    latest_version = (
        TestPackage.objects
        .filter(project=project)
        .aggregate(
            max_version=Max("version")
        )["max_version"]
        or 0
    )

    next_version = latest_version + 1

    package = TestPackage.objects.create(
        project=project,
        file=uploaded_file,
        original_filename=uploaded_file.name,
        version=next_version,
    )

    file_objects = [
        DiscoveredFile(
            package=package,
            relative_path=file_data[
                "relative_path"
            ],
            filename=file_data[
                "filename"
            ],
            extension=file_data[
                "extension"
            ],
            size=file_data[
                "size"
            ],
        )
        for file_data in discovered_files
    ]

    DiscoveredFile.objects.bulk_create(
        file_objects
    )

    return package


def build_file_tree(discovered_files):
    """
    Convert stored relative file paths into a nested
    dictionary representing the ZIP folder structure.
    """

    tree = {}

    for discovered_file in discovered_files:
        parts = PurePosixPath(
            discovered_file.relative_path
        ).parts

        current = tree

        # Build folders.
        for part in parts[:-1]:
            current = current.setdefault(
                part,
                {}
            )

        # Add file.
        current[parts[-1]] = None

    return tree