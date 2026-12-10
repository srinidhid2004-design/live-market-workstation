"""Allowlisted, fail-closed JSON diagnostics for failure-only CI artifacts."""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import stat

APPROVED = frozenset({"verification-summary.json", "cleanup-summary.json", "playwright-summary.json"})
SOURCE = Path("frontend/.cache/ci-results")
DESTINATION = Path("frontend/test-results/ci-sanitized")
MAX_BYTES = 131072
BROWSER_MAX_BYTES = 65536
KEYS = frozenset({
    "schema_version", "status", "stage", "tested_commit", "commit", "checks", "name",
    "cleanup", "failure_code", "error_category", "exit_code", "elapsed_seconds", "passed",
    "failed", "skipped", "offline", "provider_calls", "external_attempts", "warnings",
    "owned_closed", "owned_processes_closed", "tcp_refused", "ports", "listener_inventory",
    "runtime_files_removed", "checkout_removed", "disposable_removed", "result", "outcome",
    "version", "expected", "observed", "count", "available", "seconds", "source_commit",
    "browser_report", "backend_helper_overlay",
})
PRIVATE = re.compile(
    r"(?i)(?:\b[a-z]:[\\/]|(?<![\w./\\])\\\\[a-z0-9][a-z0-9._-]*\\[a-z0-9]|"
    r"/(?:Users|home)/|file:[/]{2}(?:[/\\]|[a-z0-9]))"
)
SECRET = re.compile(
    r"(?i)(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?:authorization|cookie|set-cookie)\s*:|\bBearer\s+\S+|"
    r"(?:password|api[_ -]?key|access[_ -]?token|secret)\s*[:=]\s*\S+)"
)
CODE_FIELDS = frozenset({"name", "failure_code", "error_category", "warnings", "listener_inventory", "result", "outcome"})
COMMIT_FIELDS = frozenset({"tested_commit", "commit", "source_commit"})
STATUS = frozenset({"passed", "failed", "skipped", "unavailable", "not_run"})
STAGES = frozenset({"preservation", "backend", "frontend", "browser", "startup", "connection_historical", "cleanup", "all", "clean_checkout"})
BROWSER_KEYS = frozenset({
    "schema_version", "kind", "run_id", "tested_commit", "status", "channel",
    "global_timeout_ms", "elapsed_ms", "total_tests", "tests", "active_test", "active_step",
    "errors", "io", "provenance",
})
BROWSER_STATUSES = frozenset({"running", "passed", "failed", "timedout", "interrupted"})
TEST_STATUSES = frozenset({"pending", "running", "passed", "failed", "timedOut", "interrupted", "skipped"})
STEP_CATEGORIES = frozenset({"fixture", "hook", "pw:api", "expect", "test.step", "other"})
ERROR_CATEGORIES = frozenset({"readiness", "timeout", "fixture", "teardown", "assertion", "offline", "other"})
IO_MARKERS = frozenset({"backend_started", "backend_ready", "backend_stopped", "connection_refused",
    "connection_reset", "readiness_failure", "external_blocked"})
HARNESS_FILES = frozenset({"frontend/tests/backend-service.js", "frontend/tests/backtest.spec.js",
    "frontend/tests/historical-backtest.spec.js", "frontend/tests/ai-assistant.spec.js",
    "backend/tests/historical_fixture.py", "backend/tests/ai_fixture.py"})
BROWSER_UNSAFE_TEXT = re.compile(
    r"(?i)(?:\b(?:https?|wss?|file)://|[{}]|\b(?:quoteResponse|raw_payload|provider_payload)\b|"
    r"\b(?:authorization|cookie|set-cookie|token|password|api[_ -]?key|access[_ -]?token|secret)\s*[:=]|"
    r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bnpm_[A-Za-z0-9]{36,}\b|\bxox[baprs]-[A-Za-z0-9-]{12,}\b|"
    r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b)"
)
ENVIRONMENT_ASSIGNMENT = re.compile(r"\b[A-Z][A-Z0-9_]{2,}\s*=")
BACKEND_APPS = frozenset({"app.main:app", "tests.market_feed_demo:create_demo_app",
    "tests.replay_fixture:create_replay_test_app", "tests.backtest_fixture:create_backtest_test_app",
    "tests.historical_fixture:create_historical_test_app", "tests.paper_fixture:create_paper_test_app",
    "tests.ai_fixture:create_ai_test_app",
    "tests.pnl_fixture:create_pnl_test_app", "tests.indicator_fixture:create_indicator_test_app",
    "tests.range_fixture:create_range_test_app", "other"})
PROBE_CATEGORIES = frozenset({"no_probe", "ready", "ECONNREFUSED", "ECONNRESET", "EACCES", "ETIMEDOUT",
    "request_timeout", "unexpected_health_body", "http_status", "local_http_error"})
BACKEND_SIGNALS = frozenset({"SIGTERM", "SIGKILL", "SIGINT", "SIGABRT", "other"})
BACKEND_OUTPUT = frozenset({"server_process_started", "waiting_for_application_startup",
    "application_startup_complete", "uvicorn_running", "shutting_down", "waiting_for_application_shutdown",
    "application_shutdown_complete", "server_process_finished", "import_error", "permission_error",
    "os_error", "address_in_use", "offline_blocked", "traceback"})


def approved_text(field: str | None, value: str) -> bool:
    """Summary text contains identifiers and versions, never free-form log or payload text."""
    if field in CODE_FIELDS:
        return re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,159}", value) is not None
    if field in COMMIT_FIELDS:
        return value == "unverified" or re.fullmatch(r"[0-9a-fA-F]{40}", value) is not None
    if field == "status":
        return value.lower() in STATUS
    if field == "stage":
        return value.lower() in STAGES
    if field in {"version", "expected", "observed"}:
        return re.fullmatch(r"v?[0-9]+(?:\.[0-9]+){1,3}|[0-9a-fA-F]{40,64}", value) is not None
    return False


class ArtifactRejected(ValueError):
    """Messages are fixed public-safe categories, never diagnostic contents."""


def no_reparse(path: Path) -> None:
    if path.is_symlink() or (path.exists() and getattr(path.stat(), "st_file_attributes", 0)
                            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)):
        raise ArtifactRejected("reparse_path_rejected")


def checked_path(root: Path, relative: Path, *, must_exist: bool = False) -> Path:
    root = root.resolve()
    if relative.is_absolute() or ".." in relative.parts:
        raise ArtifactRejected("outside_diagnostic_directory")
    current = root
    for part in relative.parts:
        current = current / part
        no_reparse(current)
    try:
        current.resolve().relative_to(root)
    except ValueError:
        raise ArtifactRejected("outside_diagnostic_directory") from None
    if must_exist and not current.is_file():
        raise ArtifactRejected("diagnostic_missing")
    return current


def validate_backend_helper_overlay(value) -> None:
    """Describe only the fixed reviewed test helper, never an arbitrary source path."""
    if value is None:
        return
    keys = {"file", "base_blob", "reviewed_sha256", "reviewed_raw_sha256"}
    if (not isinstance(value, dict) or set(value) != keys
            or value["file"] != "frontend/tests/backend-service.js"):
        raise ArtifactRejected("invalid_backend_helper_overlay")
    for key, length in (("base_blob", 40), ("reviewed_sha256", 64), ("reviewed_raw_sha256", 64)):
        if not isinstance(value[key], str) or re.fullmatch(r"[0-9a-f]{" + str(length) + r"}", value[key]) is None:
            raise ArtifactRejected("invalid_backend_helper_overlay")


def validate_value(value, depth: int = 0, field: str | None = None) -> None:
    if depth > 6:
        raise ArtifactRejected("diagnostic_depth_exceeded")
    if field == "browser_report":
        if value is not None:
            validate_browser_report(value)
        return
    if field == "backend_helper_overlay":
        validate_backend_helper_overlay(value)
        return
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ArtifactRejected("nonfinite_diagnostic")
        return
    if isinstance(value, str):
        if (len(value) > 160 or "\n" in value or "\r" in value or PRIVATE.search(value)
                or SECRET.search(value) or not approved_text(field, value)):
            raise ArtifactRejected("unsafe_diagnostic_text")
        return
    if isinstance(value, list):
        if len(value) > 512:
            raise ArtifactRejected("diagnostic_list_exceeded")
        for item in value:
            validate_value(item, depth + 1, field)
        return
    if isinstance(value, dict):
        if not all(isinstance(key, str) and key in KEYS for key in value):
            raise ArtifactRejected("unapproved_diagnostic_field")
        for key, item in value.items():
            validate_value(item, depth + 1, key)
        return
    raise ArtifactRejected("unapproved_diagnostic_type")


def browser_object(value, keys) -> None:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ArtifactRejected("invalid_browser_diagnostic_schema")


def browser_integer(value, maximum: int, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ArtifactRejected("invalid_browser_diagnostic_number")


def browser_enum(value, allowed) -> None:
    if not isinstance(value, str) or value not in allowed:
        raise ArtifactRejected("invalid_browser_diagnostic_status")


def browser_time(value, *, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    if (isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 360000
            or not math.isfinite(value)):
        raise ArtifactRejected("invalid_browser_diagnostic_time")


def browser_text(value, maximum: int, *, empty: bool = False) -> None:
    if (not isinstance(value, str) or len(value) > maximum or (not empty and not value)
            or any(not character.isprintable() for character in value)
            or PRIVATE.search(value) or SECRET.search(value) or BROWSER_UNSAFE_TEXT.search(value)
            or ENVIRONMENT_ASSIGNMENT.search(value)):
        raise ArtifactRejected("unsafe_browser_diagnostic_text")


def browser_file(value, *, spec: bool = False, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    browser_text(value, 180)
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts) or "\\" in value:
        raise ArtifactRejected("invalid_browser_diagnostic_file")
    pattern = (r"frontend/tests/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.spec\.js" if spec else
        r"(?:frontend/(?:tests|src)/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.(?:js|vue)|"
        r"backend/(?:tests|app)/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.py)")
    if re.fullmatch(pattern, value) is None:
        raise ArtifactRejected("invalid_browser_diagnostic_file")


def backend_time(value, *, nullable=False):
    if nullable and value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 900000 or not math.isfinite(value):
        raise ArtifactRejected("invalid_backend_diagnostic_time")


def backend_pid(value, *, nullable=False):
    if nullable and value is None:
        return
    browser_integer(value, 2147483647, 1)


def backend_identity(value):
    if not isinstance(value, str) or re.fullmatch(r"[a-f0-9]{32}", value) is None:
        raise ArtifactRejected("invalid_backend_diagnostic_identity")


def backend_utc(value):
    if not isinstance(value, str) or re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d[:]\d\d[:]\d\d\.\d{3}Z", value) is None:
        raise ArtifactRejected("invalid_backend_diagnostic_time")


def backend_guard(value):
    browser_object(value, {"python_guard", "node_guard"})
    if any(not isinstance(item, bool) for item in value.values()):
        raise ArtifactRejected("invalid_backend_diagnostic_guard")


def backend_exit(code, signal):
    if code is not None:
        browser_integer(code, 4294967295, -2147483648)
    if signal is not None:
        browser_enum(signal, BACKEND_SIGNALS)


def validate_backend_diagnostic(event):
    """Accept only classified observer events; no command paths, environment, or raw output."""
    extras = {
        "spawn": {"app_import", "interpreter_class", "cwd_class", "offline_guard", "guard_env"},
        "first_probe": set(), "probe": {"category"}, "ready": {"http_status", "exact_body"},
        "spawn_error": {"category"}, "exit": {"exit_code", "signal", "last_probe_category", "ready_process_ms"},
        "close": {"exit_code", "signal", "last_probe_category", "ready_process_ms"}, "overlap": {"previous_child_pid"},
    }
    if not isinstance(event, dict) or not isinstance(event.get("event"), str) or event["event"] not in extras:
        raise ArtifactRejected("invalid_backend_diagnostic_event")
    fields = {"schema_version", "event", "launch_id", "parent_pid", "child_pid", "at_utc", "process_elapsed_ms"} | extras[event["event"]]
    if event["event"] == "probe" and "http_status" in event:
        fields.add("http_status")
    browser_object(event, fields)
    browser_integer(event["schema_version"], 1, 1)
    backend_identity(event["launch_id"])
    backend_pid(event["parent_pid"])
    backend_pid(event["child_pid"], nullable=True)
    backend_utc(event["at_utc"])
    backend_time(event["process_elapsed_ms"])
    kind = event["event"]
    if kind == "spawn":
        browser_enum(event["app_import"], BACKEND_APPS)
        browser_enum(event["interpreter_class"], {"checkout_venv_python", "other"})
        browser_enum(event["cwd_class"], {"checkout_backend", "other"})
        if event["offline_guard"] is not True:
            raise ArtifactRejected("invalid_backend_diagnostic_guard")
        backend_guard(event["guard_env"])
    elif kind == "probe":
        browser_enum(event["category"], PROBE_CATEGORIES - {"no_probe", "ready"})
        if "http_status" in event:
            browser_integer(event["http_status"], 599, 100)
    elif kind == "ready":
        browser_integer(event["http_status"], 200, 200)
        if event["exact_body"] is not True:
            raise ArtifactRejected("invalid_backend_diagnostic_probe")
    elif kind == "spawn_error":
        browser_enum(event["category"], {"ENOENT", "EACCES", "EINVAL", "spawn_error"})
    elif kind in {"exit", "close"}:
        backend_exit(event["exit_code"], event["signal"])
        browser_enum(event["last_probe_category"], PROBE_CATEGORIES)
        backend_time(event["ready_process_ms"], nullable=True)
    elif kind == "overlap":
        backend_pid(event["previous_child_pid"])


def validate_backend_launches(launches, test_count):
    if not isinstance(launches, list) or len(launches) > 32:
        raise ArtifactRejected("invalid_backend_diagnostic_launches")
    seen = set()
    for row in launches:
        browser_object(row, {"launch_id", "test_id", "parent_pid", "child_pid", "app_import", "interpreter_class",
            "cwd_class", "offline_guard", "guard_env", "spawn_utc", "spawn_process_ms", "first_probe_ms", "ready_ms",
            "last_probe_ms", "last_probe_category", "exit_ms", "close_ms", "exit_code", "signal", "spawn_error",
            "overlap_count", "stdout_categories", "stderr_categories", "stdout_samples", "stderr_samples",
            "ambiguous_output", "reported_server_pid"})
        backend_identity(row["launch_id"])
        if row["launch_id"] in seen:
            raise ArtifactRejected("invalid_backend_diagnostic_identity")
        seen.add(row["launch_id"])
        if row["test_id"] is not None:
            browser_integer(row["test_id"], test_count, 1)
        backend_pid(row["parent_pid"])
        backend_pid(row["child_pid"], nullable=True)
        backend_pid(row["reported_server_pid"], nullable=True)
        backend_utc(row["spawn_utc"])
        backend_time(row["spawn_process_ms"])
        for name in ("first_probe_ms", "ready_ms", "last_probe_ms", "exit_ms", "close_ms"):
            backend_time(row[name], nullable=True)
            if row[name] is not None and row[name] < row["spawn_process_ms"]:
                raise ArtifactRejected("invalid_backend_diagnostic_time")
        browser_enum(row["app_import"], BACKEND_APPS)
        browser_enum(row["interpreter_class"], {"checkout_venv_python", "other"})
        browser_enum(row["cwd_class"], {"checkout_backend", "other"})
        if row["offline_guard"] is not True or not isinstance(row["ambiguous_output"], bool):
            raise ArtifactRejected("invalid_backend_diagnostic_guard")
        backend_guard(row["guard_env"])
        browser_enum(row["last_probe_category"], PROBE_CATEGORIES)
        backend_exit(row["exit_code"], row["signal"])
        if row["spawn_error"] is not None:
            browser_enum(row["spawn_error"], {"ENOENT", "EACCES", "EINVAL", "spawn_error"})
        browser_integer(row["overlap_count"], 32)
        for name in ("stdout_categories", "stderr_categories"):
            values = row[name]
            if (not isinstance(values, list) or len(values) > len(BACKEND_OUTPUT)
                    or any(not isinstance(value, str) for value in values) or len(set(values)) != len(values)):
                raise ArtifactRejected("invalid_backend_diagnostic_output")
            for value in values:
                browser_enum(value, BACKEND_OUTPUT)
        for name in ("stdout_samples", "stderr_samples"):
            if not isinstance(row[name], list) or len(row[name]) > 4:
                raise ArtifactRejected("invalid_backend_diagnostic_output")
            for value in row[name]:
                browser_text(value, 300)


def validate_browser_report(payload) -> None:
    """Validate the reporter's separate bounded schema without admitting raw logs."""
    optional = {"backend_launches", "checkpoint_metrics"}
    if not isinstance(payload, dict) or set(payload) - optional != BROWSER_KEYS:
        raise ArtifactRejected("invalid_browser_diagnostic_schema")
    browser_integer(payload["schema_version"], 1, 1)
    if (payload["kind"] != "playwright_progress" or payload["channel"] != "chrome"
            or payload["global_timeout_ms"] != 300000):
        raise ArtifactRejected("invalid_browser_diagnostic_identity")
    browser_enum(payload["status"], BROWSER_STATUSES)
    browser_integer(payload["global_timeout_ms"], 300000, 300000)
    for key, length in (("run_id", 32), ("tested_commit", 40)):
        if not isinstance(payload[key], str) or re.fullmatch(r"[0-9a-f]{" + str(length) + r"}", payload[key]) is None:
            raise ArtifactRejected("invalid_browser_diagnostic_identity")
    browser_time(payload["elapsed_ms"])
    browser_integer(payload["total_tests"], 64)
    if "backend_launches" in payload:
        validate_backend_launches(payload["backend_launches"], payload["total_tests"])
    if "checkpoint_metrics" in payload:
        metrics = payload["checkpoint_metrics"]
        browser_object(metrics, {"completed_writes", "total_write_ms", "max_write_ms"})
        browser_integer(metrics["completed_writes"], 100000)
        backend_time(metrics["total_write_ms"])
        backend_time(metrics["max_write_ms"])
        if metrics["max_write_ms"] > metrics["total_write_ms"]:
            raise ArtifactRejected("invalid_backend_diagnostic_time")
    if payload["status"] == "passed" and payload["total_tests"] == 0:
        raise ArtifactRejected("invalid_browser_diagnostic_success")
    tests = payload["tests"]
    if not isinstance(tests, list) or len(tests) != payload["total_tests"]:
        raise ArtifactRejected("invalid_browser_diagnostic_tests")
    for expected_id, item in enumerate(tests, 1):
        browser_object(item, {"id", "file", "line", "title", "status", "start_ms", "duration_ms", "end_ms"})
        browser_integer(item["id"], expected_id, expected_id)
        browser_file(item["file"], spec=True)
        browser_integer(item["line"], 1000000, 1)
        browser_text(item["title"], 256)
        browser_enum(item["status"], TEST_STATUSES)
        for field in ("start_ms", "duration_ms", "end_ms"):
            browser_time(item[field], nullable=True)
        if item["status"] == "pending" and any(item[key] is not None for key in ("start_ms", "duration_ms", "end_ms")):
            raise ArtifactRejected("invalid_browser_diagnostic_time")
        if item["status"] == "running" and (item["start_ms"] is None or item["duration_ms"] is not None or item["end_ms"] is not None):
            raise ArtifactRejected("invalid_browser_diagnostic_time")
        if item["start_ms"] is not None and item["end_ms"] is not None and item["end_ms"] < item["start_ms"]:
            raise ArtifactRejected("invalid_browser_diagnostic_time")
    active = payload["active_test"]
    if active is not None:
        browser_integer(active, len(tests), 1)
        # An aborted run retains the final in-flight fixture even when the
        # terminal test event preceded the global timeout/failure event.
        active_status = tests[active - 1]["status"]
        if active_status != "running" and not (payload["status"] in {"failed", "timedout", "interrupted"}
                and active_status in {"failed", "timedOut", "interrupted"}):
            raise ArtifactRejected("invalid_browser_diagnostic_active_test")
    step = payload["active_step"]
    if step is not None:
        browser_object(step, {"title", "category", "start_ms"})
        if active is None:
            raise ArtifactRejected("invalid_browser_diagnostic_step")
        browser_enum(step["category"], STEP_CATEGORIES)
        browser_text(step["title"], 256)
        browser_time(step["start_ms"])
    errors = payload["errors"]
    if not isinstance(errors, list) or len(errors) > 8:
        raise ArtifactRejected("invalid_browser_diagnostic_errors")
    for error in errors:
        browser_object(error, {"test_id", "category", "headline", "details", "file", "line"})
        if error["test_id"] is not None:
            browser_integer(error["test_id"], len(tests), 1)
        browser_enum(error["category"], ERROR_CATEGORIES)
        browser_text(error["headline"], 300)
        browser_text(error["details"], 2000, empty=True)
        browser_file(error["file"], nullable=True)
        if error["line"] is not None:
            browser_integer(error["line"], 1000000, 1)
    io = payload["io"]
    browser_object(io, {"stdout_bytes", "stderr_bytes", "markers"})
    for key in ("stdout_bytes", "stderr_bytes"):
        browser_integer(io[key], 8388608)
    markers = io["markers"]
    if (not isinstance(markers, list) or len(markers) > len(IO_MARKERS)
            or any(not isinstance(marker, str) or marker not in IO_MARKERS for marker in markers)
            or len(set(markers)) != len(markers)):
        raise ArtifactRejected("invalid_browser_diagnostic_markers")
    provenance = payload["provenance"]
    browser_object(provenance, {"test_root_matches", "cwd_matches", "backend_python_inside_checkout", "harness"})
    for key in ("test_root_matches", "cwd_matches", "backend_python_inside_checkout"):
        if not isinstance(provenance[key], bool):
            raise ArtifactRejected("invalid_browser_diagnostic_provenance")
    harness = provenance["harness"]
    if (not isinstance(harness, list) or len(harness) > len(HARNESS_FILES)
            or (payload["status"] == "passed" and len(harness) != len(HARNESS_FILES))):
        raise ArtifactRejected("invalid_browser_diagnostic_provenance")
    seen = set()
    for item in harness:
        browser_object(item, {"file", "sha256"})
        if not isinstance(item["file"], str) or item["file"] not in HARNESS_FILES or item["file"] in seen:
            raise ArtifactRejected("invalid_browser_diagnostic_provenance")
        seen.add(item["file"])
        if not isinstance(item["sha256"], str) or re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is None:
            raise ArtifactRejected("invalid_browser_diagnostic_provenance")
    if payload["status"] == "passed" and (active is not None or step is not None or errors
            or any(not provenance[key] for key in ("test_root_matches", "cwd_matches", "backend_python_inside_checkout"))
            or any(item["status"] not in {"passed", "skipped"} for item in tests)):
        raise ArtifactRejected("invalid_browser_diagnostic_success")
    if len((json.dumps(payload, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()) > BROWSER_MAX_BYTES:
        raise ArtifactRejected("diagnostic_size_exceeded")


def prepare(root: Path, source: Path = SOURCE, destination: Path = DESTINATION) -> int:
    """Validate the complete allowlist before copying any bytes to upload scope."""
    if source != SOURCE or destination != DESTINATION:
        raise ArtifactRejected("unapproved_diagnostic_directory")
    source_path = checked_path(root, source)
    destination_path = checked_path(root, destination)
    pending = {}
    if source_path.exists():
        if not source_path.is_dir():
            raise ArtifactRejected("unapproved_diagnostic_directory")
        for entry in source_path.iterdir():
            if entry.name not in APPROVED or not entry.is_file():
                raise ArtifactRejected("unapproved_diagnostic_file")
            checked_path(root, source / entry.name, must_exist=True)
            limit = BROWSER_MAX_BYTES if entry.name == "playwright-summary.json" else MAX_BYTES
            if entry.stat().st_size > limit:
                raise ArtifactRejected("diagnostic_size_exceeded")
            try:
                payload = json.loads(entry.read_text(encoding="utf-8"))
            except (UnicodeError, ValueError, RecursionError):
                raise ArtifactRejected("invalid_diagnostic_json") from None
            if not isinstance(payload, dict) or not payload:
                raise ArtifactRejected("invalid_diagnostic_schema")
            if entry.name == "playwright-summary.json":
                validate_browser_report(payload)
            else:
                validate_value(payload)
            content = (json.dumps(payload, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
            if len(content) > limit:
                raise ArtifactRejected("diagnostic_size_exceeded")
            pending[entry.name] = content
    # This dedicated generated directory is the only deletion target.
    if destination_path.exists():
        if not destination_path.is_dir():
            raise ArtifactRejected("unapproved_diagnostic_directory")
        for entry in destination_path.iterdir():
            if entry.name not in APPROVED or not entry.is_file():
                raise ArtifactRejected("unexpected_previous_diagnostic")
            no_reparse(entry)
        for entry in destination_path.iterdir():
            entry.unlink()
    else:
        destination_path.mkdir(parents=True)
    for name, data in pending.items():
        (destination_path / name).write_bytes(data)
    return len(pending)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--destination", type=Path, default=DESTINATION)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    try:
        count = prepare(args.root, args.source, args.destination)
        if args.github_output:
            if str(args.github_output) != os.environ.get("GITHUB_OUTPUT"):
                raise ArtifactRejected("unapproved_github_output")
            with args.github_output.open("a", encoding="utf-8", newline="\n") as output:
                output.write("has-files=" + ("true" if count else "false") + "\n")
        print(json.dumps({"status": "prepared" if count else "empty", "count": count}))
        return 0
    except (ArtifactRejected, OSError) as error:
        code = str(error) if isinstance(error, ArtifactRejected) else "diagnostic_io_failure"
        print(json.dumps({"status": "rejected", "failure_code": code}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
