import hashlib
import os
import shutil
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.migrations import (
    MigrationError, V2_INDEXES, V2_TABLES, expected_signature, migrate_database, validate_schema,
)
from app.observations import DEFAULT_DATABASE, ObservationStore
from app.replay import ReplayArchive
from tests.replay_fixture import seed_replay_fixture


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def observation_evidence(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        return (
            db.execute("SELECT * FROM observations ORDER BY observation_id").fetchall(),
            db.execute("SELECT name,seq FROM sqlite_sequence ORDER BY name").fetchall(),
            db.execute("SELECT type,name,sql FROM sqlite_master WHERE tbl_name='observations' ORDER BY name").fetchall(),
        )


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.source = self.folder / "source.sqlite3"
        self.target = self.folder / "copy.sqlite3"
        seed_replay_fixture(self.source)
        shutil.copyfile(self.source, self.target)
        self.source_hash = file_hash(self.source)
        self.assertEqual(file_hash(self.target), self.source_hash)

    def test_additive_thirteen_strict_tables_and_indexes_preserve_every_observation(self):
        before = observation_evidence(self.target)
        self.assertTrue(migrate_database(self.target))
        self.assertEqual(observation_evidence(self.target), before)
        self.assertEqual(file_hash(self.source), self.source_hash)
        self.assertNotEqual(file_hash(self.target), self.source_hash)
        with closing(sqlite3.connect(self.target)) as db:
            self.assertEqual(validate_schema(db), 2)
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "delete")
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            tables = db.execute("SELECT name,strict FROM pragma_table_list WHERE name NOT LIKE 'sqlite_%'").fetchall()
            self.assertEqual(len(tables), 14)
            self.assertTrue(all(strict == 1 for _, strict in tables))
            for name, _ in tables:
                if name != "observations":
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM "' + name + '"').fetchone()[0], 0)
            self.assertEqual(len(V2_TABLES), 13)
            self.assertEqual(len(V2_INDEXES), 14)

    def test_valid_v2_is_a_byte_preserving_noop(self):
        migrate_database(self.target)
        before = file_hash(self.target)
        self.assertFalse(migrate_database(self.target))
        self.assertEqual(file_hash(self.target), before)
        self.assertEqual(file_hash(self.source), self.source_hash)

    def test_every_injected_ddl_failure_rolls_back_schema_version_and_bytes(self):
        for position in (1, 6, 13, 14, len(V2_TABLES) + len(V2_INDEXES)):
            with self.subTest(position=position):
                before = file_hash(self.target)
                with self.assertRaises(MigrationError):
                    migrate_database(self.target, fail_after=position)
                self.assertEqual(file_hash(self.target), before)
                with closing(sqlite3.connect(self.target)) as db:
                    self.assertEqual(validate_schema(db), 1)
                self.assertEqual(list(self.folder.glob("copy.sqlite3-*")), [])

    def test_failure_after_setting_version_rolls_back_version_and_all_ddl(self):
        actual = validate_schema
        def fail_v2(db, *, versions=(1, 2)):
            if versions == (2,):
                raise MigrationError("Injected final signature failure.")
            return actual(db, versions=versions)
        with patch("app.migrations.validate_schema", side_effect=fail_v2):
            with self.assertRaises(MigrationError):
                migrate_database(self.target)
        self.assertEqual(file_hash(self.target), self.source_hash)
        with closing(sqlite3.connect(self.target)) as db:
            self.assertEqual(validate_schema(db), 1)

    def test_malformed_v1_and_v2_signatures_fail_before_any_mutation(self):
        for version in (1, 2):
            with self.subTest(version=version):
                shutil.copyfile(self.source, self.target)
                if version == 2:
                    migrate_database(self.target)
                with closing(sqlite3.connect(self.target, autocommit=True)) as db:
                    db.execute("DROP INDEX observations_source_time")
                before = file_hash(self.target)
                with self.assertRaises(MigrationError):
                    migrate_database(self.target)
                self.assertEqual(file_hash(self.target), before)

    def test_extra_objects_and_unsupported_versions_are_not_silently_adopted(self):
        for statement in ("PRAGMA user_version=0", "PRAGMA user_version=3", "CREATE TABLE unexpected(x INTEGER) STRICT"):
            with self.subTest(statement=statement):
                shutil.copyfile(self.source, self.target)
                with closing(sqlite3.connect(self.target, autocommit=True)) as db:
                    db.execute(statement)
                before = file_hash(self.target)
                with self.assertRaises(MigrationError):
                    migrate_database(self.target)
                self.assertEqual(file_hash(self.target), before)

    def test_original_same_file_hard_link_and_reserved_archive_are_refused(self):
        with self.assertRaises(MigrationError):
            migrate_database(DEFAULT_DATABASE)
        for target, protected in ((self.source, [self.source]), (self.target, [self.folder])):
            with self.subTest(target=target.name):
                with self.assertRaises(MigrationError):
                    migrate_database(target, protected_paths=protected)
        alias = self.folder / "physical-alias.sqlite3"
        try:
            os.link(self.source, alias)
        except PermissionError:
            # The managed Windows host can deny link creation. Keep the same refusal
            # and no-open assertions using controlled OS identity evidence there.
            shutil.copyfile(self.source, alias)
            actual_samefile = Path.samefile
            def samefile(path, other):
                return True if path == alias and other == self.source else actual_samefile(path, other)
            with patch.object(Path, "samefile", samefile), patch("app.migrations.sqlite3.connect") as connect:
                with self.assertRaises(MigrationError):
                    migrate_database(alias, protected_paths=[self.source])
                connect.assert_not_called()
        else:
            with patch("app.migrations.sqlite3.connect") as connect:
                with self.assertRaises(MigrationError):
                    migrate_database(alias, protected_paths=[self.source])
                connect.assert_not_called()
        self.assertEqual(file_hash(self.source), self.source_hash)

    def test_same_file_identity_refuses_an_alias_before_opening_sqlite(self):
        # Exercise the OS same-file identity seam without requiring hard-link privileges.
        alias = self.folder / "same-file-alias.sqlite3"
        shutil.copyfile(self.source, alias)
        actual_samefile = Path.samefile
        def samefile(path, other):
            if path == alias and other == self.source:
                return True
            return actual_samefile(path, other)
        with patch.object(Path, "samefile", samefile), patch("app.migrations.sqlite3.connect") as connect:
            with self.assertRaises(MigrationError):
                migrate_database(alias, protected_paths=[self.source])
            connect.assert_not_called()
        self.assertEqual(file_hash(self.source), self.source_hash)

    def test_missing_targets_and_sidecars_are_refused_without_creating_files(self):
        missing = self.folder / "missing.sqlite3"
        with self.assertRaises(MigrationError):
            migrate_database(missing)
        self.assertFalse(missing.exists())
        sidecar = self.target.with_name(self.target.name + "-journal")
        sidecar.write_bytes(b"constructed active writer marker")
        with self.assertRaises(MigrationError):
            migrate_database(self.target)
        self.assertEqual(file_hash(self.target), self.source_hash)

    def test_v1_v2_read_only_replay_and_recorder_reopening_preserve_data_and_hashes(self):
        previous = ReplayArchive(self.source).coverage()
        migrate_database(self.target)
        before = file_hash(self.target)
        self.assertEqual(ReplayArchive(self.target).coverage(), previous)
        archive = ReplayArchive(self.target)
        with archive.connect() as db:
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM observations")
        self.assertEqual(ObservationStore(self.target).read(), ObservationStore(self.source).read())
        self.assertEqual(file_hash(self.target), before)
        self.assertEqual(file_hash(self.source), self.source_hash)

    def test_schema_checks_keep_position_versions_fixed_close_and_pending_constraints(self):
        migrate_database(self.target)
        with closing(sqlite3.connect(self.target)) as db:
            self.assertEqual(validate_schema(db), 2)
            columns = {row[1]: row for row in db.execute("PRAGMA table_info(paper_orders)")}
            self.assertEqual(columns["requested_quantity"][3], 1)
            self.assertIn("expected_position_version", columns)
            self.assertIn("position_version", {row[1] for row in db.execute("PRAGMA table_info(paper_positions)")})
            sql = db.execute("SELECT sql FROM sqlite_master WHERE name='paper_orders_pending'").fetchone()[0]
            self.assertIn("WHERE status='pending'", sql)
            self.assertTrue(all("REAL" not in (entry[3] or "") for entry in expected_signature(2) if entry[2] != "observations"))


if __name__ == "__main__":
    unittest.main()
