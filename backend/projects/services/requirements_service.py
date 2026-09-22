import zipfile
from pathlib import PurePosixPath

from projects.analyzers.requirements_analyzer import (
    InvalidRequirementsFileError,
    analyze_requirements_text,
)
from projects.models import TestPackage


class RequirementsAnalysisError(Exception):
    pass


def analyze_package_requirements(
    project_id,
    package_id,
):
    try:
        package = TestPackage.objects.get(
            id=package_id,
            project_id=project_id,
        )

    except TestPackage.DoesNotExist as exc:
        raise RequirementsAnalysisError(
            "Test package was not found in the current project."
        ) from exc

    package.file.open("rb")

    try:
        with zipfile.ZipFile(
            package.file,
            "r",
        ) as archive:

            requirements_entry = None

            for entry in archive.infolist():
                if entry.is_dir():
                    continue

                path = PurePosixPath(
                    entry.filename.replace(
                        "\\",
                        "/",
                    )
                )

                if (
                    path.name.lower()
                    == "requirements.txt"
                ):
                    requirements_entry = entry
                    break

            if requirements_entry is None:
                raise RequirementsAnalysisError(
                    "requirements.txt was not found."
                )

            raw_content = archive.read(
                requirements_entry
            )

            try:
                requirements_text = (
                    raw_content.decode("utf-8")
                )

            except UnicodeDecodeError as exc:
                raise RequirementsAnalysisError(
                    "requirements.txt must be a valid UTF-8 text file."
                ) from exc

            try:
                requirements = (
                    analyze_requirements_text(
                        requirements_text
                    )
                )

            except InvalidRequirementsFileError as exc:
                raise RequirementsAnalysisError(
                    str(exc)
                ) from exc

            return {
                "package": package,
                "requirements_path": (
                    requirements_entry.filename
                ),
                "requirements": requirements,
            }

    finally:
        package.file.close()