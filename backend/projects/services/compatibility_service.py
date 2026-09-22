import io
import tokenize
import zipfile

from django.db import transaction

from projects.analyzers.python_analyzer import (
    analyze_python_source,
)
from projects.models import (
    CompatibilityAnalysis,
    FileCompatibilityResult,
    TestPackage,
)

def decode_python_source(raw_bytes):
    """
    Python source files can declare their encoding.

    Example:

        # -*- coding: utf-8 -*-

    tokenize.detect_encoding() understands
    Python's source encoding rules.
    """

    readline = io.BytesIO(
        raw_bytes
    ).readline

    encoding, _ = tokenize.detect_encoding(
        readline
    )

    return raw_bytes.decode(
        encoding
    )
@transaction.atomic
def analyze_test_package(
    project_id,
    package_id,
):
    package = TestPackage.objects.get(
        id=package_id,
        project_id=project_id,
    )

    python_files = (
        package.discovered_files
        .filter(extension=".py")
        .exclude(
            relative_path__contains="__pycache__"
        )
        .order_by("relative_path")
    )

    FileCompatibilityResult.objects.filter(
        discovered_file__package=package
    ).delete()

    total_python_files = python_files.count()

    analyzed_count = 0
    parse_error_count = 0
    files_with_assertions = 0

    selenium_detected = False
    pytest_detected = False
    unittest_detected = False

    browsers = set()
    environment_variables = set()

    file_results = []

    package.file.open("rb")

    try:
        with zipfile.ZipFile(
            package.file,
            "r",
        ) as archive:

            for discovered_file in python_files:
                try:
                    raw_source = archive.read(
                        discovered_file.relative_path
                    )

                    source = decode_python_source(
                        raw_source
                    )

                    analysis = analyze_python_source(
                        source
                    )

                except (
                    KeyError,
                    UnicodeDecodeError,
                    SyntaxError,
                ) as exc:
                    analysis = {
                        "parse_success": False,
                        "parse_error": str(exc),

                        "framework": "",
                        "uses_selenium": False,
                        "uses_pytest": False,
                        "uses_unittest": False,

                        "browsers": [],
                        "assertions_detected": 0,

                        "environment_variables": [],
                        "test_functions": [],

                        "result_reliability": "unknown",
                    }

                result = (
                    FileCompatibilityResult.objects.create(
                        discovered_file=discovered_file,

                        language="python",

                        framework=analysis[
                            "framework"
                        ],

                        parse_success=analysis[
                            "parse_success"
                        ],

                        parse_error=analysis[
                            "parse_error"
                        ],

                        uses_selenium=analysis[
                            "uses_selenium"
                        ],

                        uses_pytest=analysis[
                            "uses_pytest"
                        ],

                        uses_unittest=analysis[
                            "uses_unittest"
                        ],

                        browsers=analysis[
                            "browsers"
                        ],

                        assertions_detected=analysis[
                            "assertions_detected"
                        ],

                        environment_variables=analysis[
                            "environment_variables"
                        ],

                        test_functions=analysis[
                            "test_functions"
                        ],

                        result_reliability=analysis[
                            "result_reliability"
                        ],
                    )
                )

                file_results.append(result)

                if analysis["parse_success"]:
                    analyzed_count += 1
                else:
                    parse_error_count += 1

                if analysis["uses_selenium"]:
                    selenium_detected = True

                if analysis["uses_pytest"]:
                    pytest_detected = True

                if analysis["uses_unittest"]:
                    unittest_detected = True

                browsers.update(
                    analysis["browsers"]
                )

                environment_variables.update(
                    analysis[
                        "environment_variables"
                    ]
                )

                if (
                    analysis[
                        "assertions_detected"
                    ]
                    > 0
                ):
                    files_with_assertions += 1

    finally:
        package.file.close()

    status_value = determine_package_status(
        total_python_files=total_python_files,
        analyzed_count=analyzed_count,
        parse_error_count=parse_error_count,
        file_results=file_results,
    )

    compatibility, _ = (
        CompatibilityAnalysis.objects.update_or_create(
            package=package,
            defaults={
                "status": status_value,

                "python_file_count": (
                    total_python_files
                ),

                "analyzed_file_count": (
                    analyzed_count
                ),

                "parse_error_count": (
                    parse_error_count
                ),

                "selenium_detected": (
                    selenium_detected
                ),

                "pytest_detected": (
                    pytest_detected
                ),

                "unittest_detected": (
                    unittest_detected
                ),

                "browsers": sorted(
                    browsers
                ),

                "required_environment_variables": (
                    sorted(
                        environment_variables
                    )
                ),

                "files_with_assertions": (
                    files_with_assertions
                ),

                "analyzer_version": "1.0",
            },
        )
    )

    return compatibility, file_results

def determine_package_status(
    total_python_files,
    analyzed_count,
    parse_error_count,
    file_results,
):
    if total_python_files == 0:
        return (
            CompatibilityAnalysis
            .Status
            .UNSUPPORTED
        )

    if analyzed_count == 0:
        return (
            CompatibilityAnalysis
            .Status
            .UNSUPPORTED
        )

    if parse_error_count > 0:
        return (
            CompatibilityAnalysis
            .Status
            .PARTIALLY_SUPPORTED
        )

    has_limited_result = any(
        result.result_reliability
        in {
            FileCompatibilityResult
            .Reliability
            .LIMITED,

            FileCompatibilityResult
            .Reliability
            .UNKNOWN,
        }
        for result in file_results
    )

    if has_limited_result:
        return (
            CompatibilityAnalysis
            .Status
            .PARTIALLY_SUPPORTED
        )

    return (
        CompatibilityAnalysis
        .Status
        .SUPPORTED
    )