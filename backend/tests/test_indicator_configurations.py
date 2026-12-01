import hashlib
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.indicator_configurations import (
    ConfigurationConflict, ConfigurationNotFound, ConfigurationStore,
    ConfigurationUnavailable, ConfigurationValidationError,
)
from app.migrations import migrate_database
from app.observations import ObservationStore


SCOPE = {"chart_key": "constructed-chart", "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL", "interval": "1m"}


def create_payload(request_id="create-1", **changes):
    return {"request_id": request_id, **SCOPE, "name": "Range 2", "indicator_type": "rolling_range", "settings": {"window": 2}, "enabled": True, **changes}


def update_payload(row, request_id="edit-1", **changes):
    return {"request_id": request_id, **SCOPE, "expected_version": row["configuration_version"],
        "name": row["name"], "settings": row["settings"], "enabled": row["enabled"], **changes}


def immutable(row):
    return {key: value for key, value in row.items() if key != "is_current"}


class ConfigurationStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.path = self.folder / "configurations.sqlite3"
        ObservationStore(self.path)
        migrate_database(self.path)
        self.store = ConfigurationStore(self.path)

    def hash(self):
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def rows(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT * FROM indicator_configurations ORDER BY configuration_id").fetchall()

    def test_explicit_v2_required_and_missing_path_is_never_created(self):
        missing = self.folder / "missing.sqlite3"
        with self.assertRaises(ConfigurationUnavailable):
            ConfigurationStore(missing)
        self.assertFalse(missing.exists())
        original = self.folder / "v1.sqlite3"
        ObservationStore(original)
        before = hashlib.sha256(original.read_bytes()).hexdigest()
        with self.assertRaises(ConfigurationUnavailable):
            ConfigurationStore(original)
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), before)

    def test_create_current_query_and_restart_retain_independent_saved_settings(self):
        first = self.store.create(create_payload(name="  Range 2  "))
        second = self.store.create(create_payload("create-2", name="Range 3", settings={"window": 3}))
        self.assertEqual(first["name"], "Range 2")
        self.assertNotEqual(first["configuration_key"], second["configuration_key"])
        self.assertEqual(first["configuration_version"], 1)
        self.assertEqual(first["settings_version"], 1)
        self.assertRegex(first["created_at_utc"], r"\.\d{6}Z$")
        before = self.hash()
        self.assertEqual(ConfigurationStore(self.path).list(SCOPE), [first, second])
        self.assertEqual(self.hash(), before)

    def test_same_request_returns_original_outcome_and_conflicting_reuse_changes_nothing(self):
        payload = create_payload()
        first = self.store.create(payload)
        before = self.hash()
        self.assertEqual(self.store.create(payload), first)
        self.assertEqual(self.hash(), before)
        with self.assertRaisesRegex(ConfigurationConflict, "request_conflict"):
            self.store.create({**payload, "settings": {"window": 3}})
        self.assertEqual(self.hash(), before)
        self.assertEqual(len(self.rows()), 1)

    def test_versioned_edit_and_disable_preserve_prior_payload_and_create_retry_identity(self):
        first = self.store.create(create_payload())
        update = update_payload(first, name="Range 3", settings={"window": 3})
        second = self.store.update(first["configuration_id"], update)
        self.assertEqual(second["configuration_key"], first["configuration_key"])
        self.assertEqual(second["configuration_version"], 2)
        self.assertEqual(second["supersedes_configuration_id"], first["configuration_id"])
        self.assertFalse(self.store.get(first["configuration_id"])["is_current"])
        self.assertEqual(immutable(self.store.get(first["configuration_id"])), immutable(first))
        self.assertEqual(immutable(self.store.create(create_payload())), immutable(first))
        disabled = self.store.update(second["configuration_id"], update_payload(second, "disable-1", enabled=False))
        self.assertFalse(disabled["enabled"])
        self.assertEqual(disabled["configuration_version"], 3)
        self.assertEqual(self.store.list(SCOPE), [disabled])
        self.assertEqual(len(self.rows()), 3)
        # Resolve original accepted request before checking that its old version is stale.
        self.assertEqual(immutable(self.store.update(first["configuration_id"], update)), immutable(second))
        self.assertEqual(len(self.rows()), 3)

    def test_changed_update_target_under_same_request_conflicts_before_current_state(self):
        first = self.store.create(create_payload())
        second = self.store.create(create_payload("create-other", name="Other"))
        update = update_payload(first)
        self.store.update(first["configuration_id"], update)
        before = self.hash()
        with self.assertRaisesRegex(ConfigurationConflict, "request_conflict"):
            self.store.update(second["configuration_id"], update)
        self.assertEqual(self.hash(), before)

    def test_stale_versions_and_retired_target_are_safe_atomic_conflicts(self):
        first = self.store.create(create_payload())
        second = self.store.update(first["configuration_id"], update_payload(first))
        before = self.hash()
        for target, version in ((second["configuration_id"], 1), (first["configuration_id"], 2)):
            with self.subTest(target=target):
                with self.assertRaisesRegex(ConfigurationConflict, "stale_version"):
                    self.store.update(target, update_payload(second, "stale-" + target, expected_version=version))
                self.assertEqual(self.hash(), before)

    def test_duplicate_names_and_chart_context_rebinding_are_rejected(self):
        self.store.create(create_payload())
        before = self.hash()
        for payload, code in ((create_payload("duplicate"), "duplicate_name"),
                (create_payload("rebind", interval="5m", name="Other"), "chart_context_conflict"),
                (create_payload("rebind-mode", data_mode="replay", name="Other"), "chart_context_conflict")):
            with self.subTest(code=code):
                with self.assertRaisesRegex(ConfigurationConflict, code):
                    self.store.create(payload)
                self.assertEqual(self.hash(), before)
        other = self.store.create(create_payload("other-chart", chart_key="different-chart"))
        self.assertEqual(other["name"], "Range 2")

    def test_duplicate_edit_name_rolls_back_projection(self):
        first = self.store.create(create_payload())
        self.store.create(create_payload("second", name="Range 3", settings={"window": 3}))
        before = self.hash()
        with self.assertRaisesRegex(ConfigurationConflict, "duplicate_name"):
            self.store.update(first["configuration_id"], update_payload(first, name="Range 3"))
        self.assertEqual(self.hash(), before)
        self.assertTrue(self.store.get(first["configuration_id"])["is_current"])

    def test_store_validates_all_settings_names_and_extra_fields_before_writes(self):
        before = self.hash()
        invalid = [{"settings": {"window": value}} for value in (0, -1, True, 1.5, float("nan"), float("inf"), 501)]
        invalid += [{"settings": {"window": 2, "extra": 1}}, {"name": " "}, {"name": "x" * 65},
            {"name": "bad\nname"}, {"enabled": 1}, {"data_mode": []}, {"interval": {}},
            {"chart_key": "bad/key"}, {"request_id": "bad id"}, {"symbol": "MSFT"}, {"extra": "rejected"}]
        for changes in invalid:
            with self.subTest(changes=repr(changes)):
                with self.assertRaises(ConfigurationValidationError):
                    self.store.create(create_payload(**changes))
                self.assertEqual(self.hash(), before)

    def test_unknown_opaque_id_and_wrong_context_do_not_leak_records(self):
        row = self.store.create(create_payload())
        for identity in ("unknown", "0", "999", True, "9" * 64):
            with self.subTest(identity=identity):
                with self.assertRaises(ConfigurationNotFound):
                    self.store.get(identity)
        with self.assertRaises(ConfigurationNotFound):
            self.store.get(row["configuration_id"], {**SCOPE, "interval": "5m"})
        self.assertEqual(self.store.list({**SCOPE, "interval": "5m"}), [])

    def test_create_and_edit_commit_failures_restore_all_rows_and_projections(self):
        first = self.store.create(create_payload())
        before = self.hash()
        with patch.object(self.store, "_before_commit", side_effect=RuntimeError("Injected transaction failure.")):
            for action in (
                lambda: self.store.create(create_payload("rollback-create", name="Other")),
                lambda: self.store.update(first["configuration_id"], update_payload(first)),
            ):
                with self.assertRaises(RuntimeError):
                    action()
                self.assertEqual(self.hash(), before)
        self.assertEqual(self.store.list(SCOPE), [first])

    def test_bounded_list_never_silently_drops_a_current_saved_configuration(self):
        self.store.create(create_payload())
        self.store.create(create_payload("second", name="Range 3"))
        with self.assertRaises(ConfigurationUnavailable):
            self.store.list(SCOPE, limit=1)
        with self.assertRaises(ConfigurationValidationError):
            self.store.list(SCOPE, limit=0)

    def test_current_context_limit_rejects_new_configuration_without_mutating_history(self):
        for index in range(100):
            self.store.create(create_payload("create-" + str(index), name="Range " + str(index)))
        before = self.hash()
        with self.assertRaisesRegex(ConfigurationConflict, "configuration_limit"):
            self.store.create(create_payload("overflow", name="Overflow"))
        self.assertEqual(self.hash(), before)
        self.assertEqual(len(self.store.list(SCOPE)), 100)

    def test_connection_foreign_keys_and_query_only_read_guarantees(self):
        with self.store._connection() as db:
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM observations")


if __name__ == "__main__":
    unittest.main()
