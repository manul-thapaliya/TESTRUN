from packaging.requirements import (
    InvalidRequirement,
    Requirement,
)


class InvalidRequirementsFileError(Exception):
    pass


def analyze_requirements_text(requirements_text):
    requirements = []

    for line_number, raw_line in enumerate(
        requirements_text.splitlines(),
        start=1,
    ):
        line = raw_line.strip()

        # Ignore empty lines.
        if not line:
            continue

        # Ignore comments.
        if line.startswith("#"):
            continue

        try:
            requirement = Requirement(line)

        except InvalidRequirement as exc:
            raise InvalidRequirementsFileError(
                f"Invalid requirement on line {line_number}: {line}"
            ) from exc

        requirements.append(
            {
                "name": requirement.name,
                "specifier": str(
                    requirement.specifier
                ),
                "extras": sorted(
                    requirement.extras
                ),
                "marker": (
                    str(requirement.marker)
                    if requirement.marker
                    else None
                ),
                "original": line,
            }
        )

    if not requirements:
        raise InvalidRequirementsFileError(
            "requirements.txt does not contain any valid dependencies."
        )

    return requirements