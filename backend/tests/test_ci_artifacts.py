"""Failure artifacts contain only reviewed, bounded, public-safe summaries."""
import importlib.util
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ci_artifact_sanitizer", ROOT / "scripts/sanitize-artifacts.py")
ARTIFACTS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ARTIFACTS)


def browser_payload(status="failed"):
    """Constructed reporter evidence, never a provider or machine dump."""
    return {
        "schema_version": 1, "kind": "playwright_progress", "run_id": "b" * 32,
        "tested_commit": "a" * 40, "status": status, "channel": "chrome",
        "global_timeout_ms": 300000, "elapsed_ms": 302000, "total_tests": 2,
        "tests": [
            {"id": 1, "file": "frontend/tests/connection.spec.js", "line": 10,
             "title": "local health and recovery", "status": "passed", "start_ms": 1,
             "duration_ms": 1000, "end_ms": 1001},
            {"id": 2, "file": "frontend/tests/historical-backtest.spec.js", "line": 120,
             "title": "saved historical backtest", "status": "interrupted", "start_ms": 1002,
             "duration_ms": 300000, "end_ms": 301002},
        ],
        "active_test": 2,
        "active_step": {"title": "historicalBackend", "category": "fixture", "start_ms": 1003},
        "errors": [{"test_id": 2, "category": "timeout", "headline": "Test timeout of 45000ms exceeded.",
            "details": "Backend readiness timed out (last probe: ECONNREFUSED).",
            "file": "frontend/tests/historical-backtest.spec.js", "line": 120}],
        "io": {"stdout_bytes": 512, "stderr_bytes": 128, "markers": ["connection_refused"]},
        "provenance": {"test_root_matches": True, "cwd_matches": True,
            "backend_python_inside_checkout": True,
            "harness": [{"file": name, "sha256": "c" * 64} for name in sorted(ARTIFACTS.HARNESS_FILES)]},
    }


def backend_launch():
    return {"launch_id": "d" * 32, "test_id": 1, "parent_pid": 100, "child_pid": 200,
        "app_import": "app.main:app", "interpreter_class": "checkout_venv_python", "cwd_class": "checkout_backend",
        "offline_guard": True, "guard_env": {"python_guard": True, "node_guard": True},
        "spawn_utc": "2026-12-08T15:00:00.000Z", "spawn_process_ms": 10, "first_probe_ms": 12,
        "ready_ms": 12000, "last_probe_ms": 12000, "last_probe_category": "ready", "exit_ms": 13000,
        "close_ms": 13001, "exit_code": 0, "signal": None, "spawn_error": None, "overlap_count": 0,
        "stdout_categories": [], "stderr_categories": ["server_process_started", "application_startup_complete"],
        "stdout_samples": [], "stderr_samples": ["INFO: Started server process [201]", "RuntimeError: Failed loading [path]"],
        "ambiguous_output": False, "reported_server_pid": 201}


def backend_event(kind="spawn", **extras):
    event = {"schema_version": 1, "event": kind, "launch_id": "d" * 32, "parent_pid": 100,
        "child_pid": 200, "at_utc": "2026-12-08T15:00:00.000Z", "process_elapsed_ms": 10}
    if kind == "spawn":
        event.update(app_import="app.main:app", interpreter_class="checkout_venv_python", cwd_class="checkout_backend",
            offline_guard=True, guard_env={"python_guard": True, "node_guard": True})
    event.update(extras)
    return event


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / ARTIFACTS.SOURCE
        self.source.mkdir(parents=True)

    def write(self, payload, name="verification-summary.json"):
        path = self.source / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_safe_summary_is_the_only_uploaded_content(self):
        self.write({"schema_version": 1, "status": "failed", "stage": "backend", "exit_code": 1,
            "checks": [{"name": "backend", "status": "failed", "elapsed_seconds": 2.5}],
            "tested_commit": "a" * 40, "provider_calls": 0})
        self.assertEqual(ARTIFACTS.prepare(self.root), 1)
        output = self.root / ARTIFACTS.DESTINATION / "verification-summary.json"
        self.assertEqual(json.loads(output.read_text())["stage"], "backend")
        self.assertEqual([p.name for p in output.parent.iterdir()], [output.name])

    def test_empty_input_produces_no_artifact(self):
        self.assertEqual(ARTIFACTS.prepare(self.root), 0)

    def test_fixed_reviewed_backend_helper_overlay_is_preserved(self):
        overlay = {"file": "frontend/tests/backend-service.js", "base_blob": "a" * 40,
            "reviewed_sha256": "b" * 64, "reviewed_raw_sha256": "c" * 64}
        self.write({"status": "failed", "stage": "clean_checkout", "tested_commit": "a" * 40,
            "backend_helper_overlay": overlay})
        self.assertEqual(ARTIFACTS.prepare(self.root), 1)
        output = self.root / ARTIFACTS.DESTINATION / "verification-summary.json"
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["backend_helper_overlay"], overlay)

    def test_absent_or_null_backend_helper_overlay_keeps_old_summaries_valid(self):
        for payload in ({"status": "failed"}, {"status": "failed", "backend_helper_overlay": None}):
            with self.subTest(has_overlay="backend_helper_overlay" in payload):
                self.write(payload)
                self.assertEqual(ARTIFACTS.prepare(self.root), 1)
        for field in ("file", "base_blob", "reviewed_sha256", "reviewed_raw_sha256"):
            with self.subTest(field=field), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_value({field: "not a generic approved field"})

    def test_backend_helper_overlay_rejects_other_paths_unknown_fields_and_invalid_hashes(self):
        original = {"file": "frontend/tests/backend-service.js", "base_blob": "a" * 40,
            "reviewed_sha256": "b" * 64, "reviewed_raw_sha256": "c" * 64}
        variants = [True, [], "not metadata", {}, {**original, "unknown": True},
            {**original, "file": "backend/app/main.py"}, {**original, "file": "../backend-service.js"},
            {**original, "file": "C:" + chr(92) + "Users" + chr(92) + "private"},
            {**original, "file": "frontend/tests/../tests/backend-service.js"}]
        for field, length in (("base_blob", 40), ("reviewed_sha256", 64), ("reviewed_raw_sha256", 64)):
            variants += [{**original, field: value} for value in (None, True, 1, [], {}, "", "a" * (length - 1),
                "a" * (length + 1), "A" * length, "g" * length, "a" * (length - 1) + "\n")]
        for index, overlay in enumerate(variants):
            with self.subTest(index=index), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_value({"backend_helper_overlay": overlay})

    def test_credentials_are_rejected_without_copy(self):
        for value in ["ghp_" + "a" * 40, "Bearer " + "testcredential", "Author" + "ization: secret",
                      "Cook" + "ie: session=test", "api_" + "key=private"]:
            with self.subTest(value=value[:4]):
                self.write({"failure_code": value})
                with self.assertRaises(ARTIFACTS.ArtifactRejected):
                    ARTIFACTS.prepare(self.root)
                self.assertFalse((self.root / ARTIFACTS.DESTINATION).exists())

    def test_private_paths_are_rejected(self):
        for value in ["C:" + chr(92) + "Users" + chr(92) + "private", "/" + "home/private/work",
                      "file:" + "//private", "file:" + "///private",
                      chr(92) * 2 + "server" + chr(92) + "share"]:
            with self.subTest(value=value[:3]):
                self.write({"failure_code": value})
                with self.assertRaises(ARTIFACTS.ArtifactRejected):
                    ARTIFACTS.prepare(self.root)

    def test_environment_headers_payload_and_unknown_fields_are_rejected(self):
        for key in ["environment", "authorization", "cookies", "raw_payload", "quoteResponse", "snapshot"]:
            self.write({key: "not allowed"})
            with self.subTest(key=key), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.prepare(self.root)

    def test_serialized_payload_under_an_approved_key_is_rejected(self):
        constructed_payload = json.dumps({"quoteResponse": {"result": [{"symbol": "TEST", "price": 1}]}})
        for key in ["failure_code", "name", "warnings"]:
            value = [constructed_payload] if key == "warnings" else constructed_payload
            self.write({key: value})
            with self.subTest(key=key), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.prepare(self.root)

    def test_fixed_codes_and_cleanup_diagnostics_remain_accepted(self):
        self.write({"status": "failed", "stage": "frontend", "failure_code": "cleanup_unconfirmed",
            "error_category": "InvalidOperationException", "tested_commit": "a" * 40,
            "warnings": ["earlier_failure_owned_child_exit_timeout"],
            "cleanup": {"owned_closed": True, "tcp_refused": True, "listener_inventory": "unavailable"}})
        self.assertEqual(ARTIFACTS.prepare(self.root), 1)

    def test_runtime_database_cache_and_arbitrary_logs_are_rejected(self):
        for name in ["recording.sqlite3", "provider-cache.json", "server.log", "snapshot.json"]:
            path = self.write({"status": "failed"}, name)
            with self.subTest(name=name), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.prepare(self.root)
            path.unlink()

    def test_size_and_nonfinite_or_multiline_values_are_rejected(self):
        self.write({"failure_code": "x" * (ARTIFACTS.MAX_BYTES + 1)})
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.prepare(self.root)
        for value in [float("nan"), float("inf"), "line\nline", "x" * 161]:
            self.write({"failure_code": value})
            with self.subTest(kind=type(value).__name__), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.prepare(self.root)

    def test_validation_is_atomic_before_any_copy(self):
        self.write({"status": "failed"})
        self.write({"environment": "not allowed"}, "cleanup-summary.json")
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.prepare(self.root)
        self.assertFalse((self.root / ARTIFACTS.DESTINATION).exists())

    def test_outside_or_unapproved_destination_is_refused(self):
        for destination in [Path("../outside"), Path("other"), Path("frontend/.cache")]:
            with self.subTest(destination=str(destination)), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.prepare(self.root, destination=destination)

    def test_reparse_diagnostic_is_rejected(self):
        self.write({"status": "failed"})
        from unittest.mock import patch
        original = ARTIFACTS.no_reparse
        def reject(path):
            if path.name == "verification-summary.json":
                raise ARTIFACTS.ArtifactRejected("reparse_path_rejected")
            return original(path)
        with patch.object(ARTIFACTS, "no_reparse", side_effect=reject), self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.prepare(self.root)

    def test_unexpected_previous_output_is_not_deleted(self):
        target = self.root / ARTIFACTS.DESTINATION
        target.mkdir(parents=True)
        sentinel = target / "not-owned.txt"
        sentinel.write_text("preserve")
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.prepare(self.root)
        self.assertEqual(sentinel.read_text(), "preserve")

    def test_browser_failure_keeps_completed_tests_final_fixture_error_and_timing(self):
        payload = browser_payload()
        self.write({"status": "failed", "stage": "browser", "browser_report": payload})
        self.write({"status": "failed", "stage": "cleanup", "browser_report": None}, "cleanup-summary.json")
        self.write(payload, "playwright-summary.json")
        self.assertEqual(ARTIFACTS.prepare(self.root), 3)
        output = self.root / ARTIFACTS.DESTINATION / "playwright-summary.json"
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), payload)
        self.assertEqual(payload["tests"][0]["duration_ms"], 1000)
        self.assertEqual(payload["active_step"]["title"], "historicalBackend")

    def test_running_browser_checkpoint_is_accepted_before_run_end(self):
        payload = browser_payload("running")
        payload["tests"][1].update(status="running", duration_ms=None, end_ms=None)
        payload["errors"] = []
        ARTIFACTS.validate_browser_report(payload)
        self.write(payload, "playwright-summary.json")
        self.assertEqual(ARTIFACTS.prepare(self.root), 1)

    def test_browser_startup_error_before_test_discovery_is_retained_but_never_passes(self):
        payload = browser_payload()
        payload.update(total_tests=0, tests=[], active_test=None, active_step=None)
        payload["provenance"].update(test_root_matches=False, cwd_matches=False,
            backend_python_inside_checkout=False, harness=[])
        payload["errors"][0].update(test_id=None, category="other", headline="Reporter startup failed.")
        ARTIFACTS.validate_browser_report(payload)
        self.write(payload, "playwright-summary.json")
        self.assertEqual(ARTIFACTS.prepare(self.root), 1)
        payload.update(status="passed", errors=[])
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.validate_browser_report(payload)

    def test_browser_failure_context_is_terminal_only_for_a_failed_run(self):
        payload = browser_payload()
        ARTIFACTS.validate_browser_report(payload)
        for status in ("running", "passed"):
            payload["status"] = status
            with self.subTest(status=status), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_browser_report(payload)

    def test_browser_narratives_reject_private_credentials_payload_and_environment(self):
        unsafe = ["C:" + chr(92) + "Users" + chr(92) + "private", "Cook" + "ie: session=private",
            "Bear" + "er private", json.dumps({"quoteResponse": {"result": [1]}}),
            "PATH" + "=/usr/bin", "https:" + "//example.invalid/private", "hidden" + chr(0x200B) + "text",
            "Cookie" + "=private", "Author" + "ization=private", "token" + ":private",
            "AKIA" + "A" * 16, "npm_" + "a" * 36, "xoxb-" + "1" * 15,
            "eyJ" + "a" * 8 + "." + "b" * 8 + "." + "c" * 8]
        for value in unsafe:
            for field in ("title", "headline", "details", "step"):
                payload = browser_payload()
                if field == "title":
                    payload["tests"][0]["title"] = value
                elif field == "step":
                    payload["active_step"]["title"] = value
                else:
                    payload["errors"][0][field] = value
                with self.subTest(field=field, kind=unsafe.index(value)), self.assertRaises(ARTIFACTS.ArtifactRejected):
                    ARTIFACTS.validate_browser_report(payload)

    def test_redacted_browser_details_do_not_loosen_generic_summary_text(self):
        payload = browser_payload()
        payload["errors"][0]["details"] = "Expected: 0 shares | Received: Unavailable | [path] [url] [redacted]"
        ARTIFACTS.validate_value({"browser_report": payload})
        ARTIFACTS.validate_value({"browser_report": None})
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.validate_value({"name": "arbitrary free form text"})

    def test_browser_unknown_nested_fields_and_invalid_enums_are_rejected(self):
        mutations = [lambda p: p.update(environment="not allowed"),
            lambda p: p["tests"][0].update(raw_payload="not allowed"),
            lambda p: p["errors"][0].update(snapshot="not allowed"),
            lambda p: p.update(status={}), lambda p: p["tests"][0].update(status=[]),
            lambda p: p["active_step"].update(category={}), lambda p: p["errors"][0].update(category=[]),
            lambda p: p["provenance"].update(extra=True)]
        for number, mutate in enumerate(mutations):
            payload = browser_payload()
            mutate(payload)
            with self.subTest(number=number), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_browser_report(payload)

    def test_browser_identity_lists_numbers_and_deadline_are_bounded(self):
        mutations = [lambda p: p.update(global_timeout_ms=360000), lambda p: p.update(global_timeout_ms=True),
            lambda p: p.update(total_tests=65), lambda p: p.update(run_id="not-a-run"),
            lambda p: p.update(tested_commit="not-a-commit"), lambda p: p.update(elapsed_ms=float("nan")),
            lambda p: p.update(elapsed_ms=10 ** 1000), lambda p: p.update(active_test=True),
            lambda p: p["tests"][0].update(id=2), lambda p: p["tests"][0].update(line=0),
            lambda p: p["tests"][1].update(end_ms=-1), lambda p: p["io"].update(stdout_bytes=8388609),
            lambda p: p["io"].update(markers=["external_hostname"]),
            lambda p: p.update(errors=[deepcopy(p["errors"][0]) for _ in range(9)]),
            lambda p: p["errors"][0].update(details="x" * 2001)]
        for number, mutate in enumerate(mutations):
            payload = browser_payload()
            mutate(payload)
            with self.subTest(number=number), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_browser_report(payload)

    def test_browser_file_provenance_and_success_are_not_invented(self):
        payload = browser_payload()
        for value in ("../private.spec.js", "frontend/tests/../private.spec.js", "backend/app/main.py"):
            payload["tests"][0]["file"] = value
            with self.subTest(file=value), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_browser_report(payload)
        payload = browser_payload()
        payload["provenance"]["harness"][1] = deepcopy(payload["provenance"]["harness"][0])
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.validate_browser_report(payload)
        payload = browser_payload()
        payload["provenance"]["harness"][0]["sha256"] = "not-a-hash"
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.validate_browser_report(payload)
        payload = browser_payload("passed")
        payload.update(active_test=None, active_step=None, errors=[])
        payload["tests"][1].update(status="passed")
        ARTIFACTS.validate_browser_report(payload)
        payload["provenance"]["cwd_matches"] = False
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.validate_browser_report(payload)
        payload["status"] = "failed"
        ARTIFACTS.validate_browser_report(payload)

    def test_browser_file_has_a_separate_64_kib_limit(self):
        path = self.write(browser_payload(), "playwright-summary.json")
        path.write_bytes(b" " * ARTIFACTS.BROWSER_MAX_BYTES + path.read_bytes())
        self.assertLess(path.stat().st_size, ARTIFACTS.MAX_BYTES)
        with self.assertRaisesRegex(ARTIFACTS.ArtifactRejected, "diagnostic_size_exceeded"):
            ARTIFACTS.prepare(self.root)

    def test_browser_validation_is_atomic_before_existing_summaries_are_copied(self):
        self.write({"status": "failed", "stage": "browser"})
        payload = browser_payload()
        payload["errors"][0]["details"] = json.dumps({"quoteResponse": [1]})
        self.write(payload, "playwright-summary.json")
        with self.assertRaises(ARTIFACTS.ArtifactRejected):
            ARTIFACTS.prepare(self.root)
        self.assertFalse((self.root / ARTIFACTS.DESTINATION).exists())

    def test_classified_backend_launches_and_checkpoint_measurements_remain_bounded_and_optional(self):
        payload = browser_payload()
        payload["backend_launches"] = [backend_launch()]
        payload["checkpoint_metrics"] = {"completed_writes": 100, "total_write_ms": 250.5, "max_write_ms": 10.5}
        self.write(payload, "playwright-summary.json")
        self.assertEqual(ARTIFACTS.prepare(self.root), 1)
        self.assertEqual(payload["backend_launches"][0]["ready_ms"] - payload["backend_launches"][0]["spawn_process_ms"], 11990)
        self.assertNotEqual(payload["backend_launches"][0]["child_pid"], payload["backend_launches"][0]["reported_server_pid"])
        del payload["backend_launches"]
        del payload["checkpoint_metrics"]
        ARTIFACTS.validate_browser_report(payload)

    def test_backend_launch_private_paths_raw_payload_unknown_fields_and_unbounded_values_are_refused(self):
        mutations = [lambda row: row.update(environment="private"), lambda row: row.update(app_import="unreviewed:app"),
            lambda row: row.update(child_pid=-1), lambda row: row.update(last_probe_category="provider_endpoint"),
            lambda row: row.update(ready_ms=-1), lambda row: row.update(spawn_process_ms=900001),
            lambda row: row.update(stdout_categories=[{}]), lambda row: row.update(stdout_categories=["raw_payload"]),
            lambda row: row.update(stderr_samples=["C:" + chr(92) + "Users" + chr(92) + "private"]),
            lambda row: row.update(stderr_samples=["x"] * 5), lambda row: row.update(stderr_samples=["x" * 301]),
            lambda row: row.update(stderr_samples=[json.dumps({"raw_payload": [1]})]),
            lambda row: row.update(stdout_samples=["PATH" + "=private"]), lambda row: row.update(ambiguous_output=1),
            lambda row: row["guard_env"].update(unknown=True)]
        for number, mutate in enumerate(mutations):
            payload = browser_payload()
            row = backend_launch()
            mutate(row)
            payload["backend_launches"] = [row]
            with self.subTest(number=number), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_browser_report(payload)
        for metrics in ({"completed_writes": 1, "total_write_ms": 1, "max_write_ms": 2},
                        {"completed_writes": True, "total_write_ms": 0, "max_write_ms": 0}):
            payload = browser_payload()
            payload["checkpoint_metrics"] = metrics
            with self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_browser_report(payload)

    def test_standalone_observer_events_use_the_same_closed_schema(self):
        events = [backend_event(), backend_event("first_probe"),
            backend_event("probe", category="ECONNREFUSED"), backend_event("probe", category="http_status", http_status=503),
            backend_event("ready", http_status=200, exact_body=True), backend_event("spawn_error", category="ENOENT"),
            backend_event("overlap", previous_child_pid=199)]
        for kind in ("exit", "close"):
            events.append(backend_event(kind, exit_code=0, signal=None, last_probe_category="ready", ready_process_ms=100))
        for event in events:
            ARTIFACTS.validate_backend_diagnostic(event)
        bad = [backend_event(environment="private"), backend_event(app_import="unreviewed:app"),
            backend_event("probe", category="raw_payload"), backend_event("ready", http_status=200, exact_body=False),
            backend_event("exit", exit_code=None, signal="private", last_probe_category="ready", ready_process_ms=1),
            backend_event("spawn_error", category="unknown"), backend_event("first_probe", child_pid=True)]
        for number, event in enumerate(bad):
            with self.subTest(number=number), self.assertRaises(ARTIFACTS.ArtifactRejected):
                ARTIFACTS.validate_backend_diagnostic(event)


if __name__ == "__main__":
    unittest.main()
