from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


EVIDENCE_ROOT = Path(
    os.environ.get(
        "TESTRUN_EVIDENCE_DIR",
        "/evidence",
    )
)


# --------------------------------------------------
# Time / evidence helpers
# --------------------------------------------------

def utc_now() -> str:
    return datetime.now(
        timezone.utc
    ).isoformat()


def write_event(
    event_type: str,
    **payload,
) -> None:
    EVIDENCE_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )

    event = {
        "event": event_type,
        "timestamp": utc_now(),
        **payload,
    }

    events_path = EVIDENCE_ROOT / "events.jsonl"

    with events_path.open(
        "a",
        encoding="utf-8",
    ) as handle:
        handle.write(
            json.dumps(
                event,
                ensure_ascii=False,
            )
        )
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())


def write_json(
    filename: str,
    data: dict,
) -> None:
    EVIDENCE_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )

    path = EVIDENCE_ROOT / filename

    path.write_text(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def write_text(
    filename: str,
    content: str,
) -> None:
    EVIDENCE_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )

    path = EVIDENCE_ROOT / filename

    path.write_text(
        content or "",
        encoding="utf-8",
    )


# --------------------------------------------------
# Process execution
# --------------------------------------------------

def run_command(
    command,
    cwd=None,
):
    started = time.monotonic()

    process = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        errors="replace",
    )

    duration_ms = int(
        (time.monotonic() - started)
        * 1000
    )

    return (
        process.returncode,
        process.stdout,
        process.stderr,
        duration_ms,
    )


# --------------------------------------------------
# Environment discovery
# --------------------------------------------------

def capture_environment() -> None:
    write_event(
        "environment_capture_started"
    )

    environment = {
        "python_version": platform.python_version(),
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "chromium": shutil.which("chromium"),
        "google_chrome": shutil.which("google-chrome"),
    }

    write_json(
        "environment.json",
        environment,
    )

    write_event(
        "environment_captured",
        **environment,
    )


# --------------------------------------------------
# Browser verification
# --------------------------------------------------

def verify_browser_runtime() -> bool:
    write_event(
        "browser_verification_started"
    )

    chromium_path = shutil.which(
        "chromium"
    )

    if not chromium_path:
        write_event(
            "browser_verification_failed",
            reason="chromium_not_found",
        )

        write_json(
            "browser_environment.json",
            {
                "chromium_found": False,
                "chromium_path": None,
                "selenium_available": False,
            },
        )

        return False

    selenium_available = False

    try:
        import selenium  # noqa: F401

        selenium_available = True
    except Exception as exc:
        write_event(
            "browser_verification_failed",
            reason="selenium_import_failed",
            error=str(exc),
        )

    browser_environment = {
        "chromium_found": True,
        "chromium_path": chromium_path,
        "selenium_available": selenium_available,
    }

    write_json(
        "browser_environment.json",
        browser_environment,
    )

    if not selenium_available:
        return False

    write_event(
        "browser_verification_succeeded",
        chromium_path=chromium_path,
    )

    return True


# --------------------------------------------------
# Dependency installation
# --------------------------------------------------

def install_requirements(
    requirements_file: Path,
) -> bool:
    write_event(
        "dependency_install_started",
        requirements_file=str(
            requirements_file
        ),
    )

    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "-r",
        str(requirements_file),
    ]

    write_event(
        "dependency_install_command",
        command=command,
    )

    (
        exit_code,
        stdout,
        stderr,
        duration_ms,
    ) = run_command(command)

    write_text(
        "dependency_install_stdout.log",
        stdout,
    )

    write_text(
        "dependency_install_stderr.log",
        stderr,
    )

    write_json(
        "dependency_install.json",
        {
            "requirements_file": str(
                requirements_file
            ),
            "command": command,
            "exit_code": exit_code,
            "duration_ms": duration_ms,
            "stdout_file": (
                "dependency_install_stdout.log"
            ),
            "stderr_file": (
                "dependency_install_stderr.log"
            ),
            "success": exit_code == 0,
        },
    )

    write_event(
        "dependency_install_finished",
        requirements_file=str(
            requirements_file
        ),
        exit_code=exit_code,
        duration_ms=duration_ms,
        stdout_file=(
            "dependency_install_stdout.log"
        ),
        stderr_file=(
            "dependency_install_stderr.log"
        ),
    )

    if exit_code != 0:
        write_event(
            "dependency_install_failed",
            exit_code=exit_code,
        )

        return False

    write_event(
        "dependency_install_succeeded"
    )

    return True


# --------------------------------------------------
# Installed environment
# --------------------------------------------------

def capture_installed_environment() -> bool:
    write_event(
        "environment_verification_started"
    )

    command = [
        sys.executable,
        "-m",
        "pip",
        "freeze",
    ]

    (
        exit_code,
        stdout,
        stderr,
        duration_ms,
    ) = run_command(command)

    write_text(
        "pip_freeze.log",
        stdout,
    )

    write_text(
        "pip_freeze_stderr.log",
        stderr,
    )

    write_json(
        "installed_environment.json",
        {
            "exit_code": exit_code,
            "duration_ms": duration_ms,
            "packages_file": "pip_freeze.log",
            "stderr_file": (
                "pip_freeze_stderr.log"
            ),
        },
    )

    write_event(
        "environment_verification_finished",
        exit_code=exit_code,
        duration_ms=duration_ms,
        packages_file="pip_freeze.log",
    )

    return exit_code == 0


# --------------------------------------------------
# Test execution
# --------------------------------------------------

def execute_test_file(
    test_file: Path,
) -> int:
    write_event(
        "file_execution_requested",
        file=str(test_file),
    )

    if not test_file.exists():
        write_event(
            "file_missing",
            file=str(test_file),
        )

        return 5

    if not test_file.is_file():
        write_event(
            "file_invalid",
            file=str(test_file),
        )

        return 5

    if test_file.suffix.lower() != ".py":
        write_event(
            "file_type_invalid",
            file=str(test_file),
        )

        return 5

    command = [
        sys.executable,
        str(test_file),
    ]

    write_event(
        "process_started",
        command=command,
        cwd=str(test_file.parent),
    )

    started_at = utc_now()
    started = time.monotonic()

    process = subprocess.run(
        command,
        cwd=str(test_file.parent),
        capture_output=True,
        text=True,
        errors="replace",
    )

    duration_ms = int(
        (time.monotonic() - started)
        * 1000
    )

    finished_at = utc_now()

    write_text(
        "stdout.log",
        process.stdout,
    )

    write_text(
        "stderr.log",
        process.stderr,
    )

    execution_result = {
        "file": str(test_file),
        "command": command,
        "cwd": str(test_file.parent),
        "exit_code": process.returncode,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_ms": duration_ms,
        "stdout_file": "stdout.log",
        "stderr_file": "stderr.log",
        "success": process.returncode == 0,
    }

    write_json(
        "execution.json",
        execution_result,
    )

    write_event(
        "process_exited",
        file=str(test_file),
        exit_code=process.returncode,
        duration_ms=duration_ms,
        stdout_file="stdout.log",
        stderr_file="stderr.log",
    )

    return process.returncode


# --------------------------------------------------
# Main runner
# --------------------------------------------------

def main() -> int:
    EVIDENCE_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )

    write_event(
        "runner_started",
        pid=os.getpid(),
    )

    # ----------------------------------------------
    # Arguments
    # ----------------------------------------------

    if len(sys.argv) < 3:
        write_event(
            "runner_error",
            error=(
                "Expected project root "
                "and test file."
            ),
        )

        return 2

    project_root = Path(
        sys.argv[1]
    )

    test_file = Path(
        sys.argv[2]
    )

    write_event(
        "execution_context_received",
        project_root=str(project_root),
        test_file=str(test_file),
    )

    # ----------------------------------------------
    # Project root
    # ----------------------------------------------

    if (
        not project_root.exists()
        or not project_root.is_dir()
    ):
        write_event(
            "project_root_invalid",
            project_root=str(project_root),
        )

        return 2

    # ----------------------------------------------
    # Environment
    # ----------------------------------------------

    capture_environment()

    # ----------------------------------------------
    # Browser runtime
    # ----------------------------------------------

    if not verify_browser_runtime():
        write_event(
            "preparation_failed",
            reason="browser_runtime_unavailable",
        )

        return 4

    # ----------------------------------------------
    # Requirements
    # ----------------------------------------------

    requirements_file = (
        project_root
        / "requirements.txt"
    )

    write_event(
        "requirements_lookup_started",
        project_root=str(project_root),
        expected_file=str(
            requirements_file
        ),
    )

    if (
        not requirements_file.exists()
        or not requirements_file.is_file()
    ):
        write_event(
            "requirements_file_missing",
            requirements_file=str(
                requirements_file
            ),
        )

        return 3

    write_event(
        "requirements_file_found",
        requirements_file=str(
            requirements_file
        ),
    )

    # ----------------------------------------------
    # Install dependencies
    # ----------------------------------------------

    if not install_requirements(
        requirements_file
    ):
        write_event(
            "preparation_failed",
            reason=(
                "dependency_installation_failed"
            ),
        )

        return 4

    # ----------------------------------------------
    # Verify installed environment
    # ----------------------------------------------

    if not capture_installed_environment():
        write_event(
            "preparation_failed",
            reason=(
                "environment_verification_failed"
            ),
        )

        return 4

    write_event(
        "environment_ready"
    )

    # ----------------------------------------------
    # Execute selected file
    # ----------------------------------------------

    exit_code = execute_test_file(
        test_file
    )

    # ----------------------------------------------
    # Final state
    # ----------------------------------------------

    if exit_code == 0:
        write_event(
            "runner_finished",
            exit_code=0,
            status="completed",
        )
    else:
        write_event(
            "runner_finished",
            exit_code=exit_code,
            status="execution_failed",
        )

    return exit_code


if __name__ == "__main__":
    raise SystemExit(
        main()
    )