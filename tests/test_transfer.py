"""Move generated transcripts and a live, committed WAL to a new home."""

import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codermantle import transfer
from codermantle.paths import Layout


class TransferTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.old = Layout(base / "Old user")
        self.new = Layout(base / "新用户 B")
        self.backup = base / "Private export"
        self.source = self.old.home / ".config/superpowers"
        self.destination = self.new.home / ".config/superpowers"
        self.archive = Path("conversation-archive/project one/test.jsonl")
        self.summary = self.archive.with_name("test-summary.txt")
        self.database = Path("conversation-index/db.sqlite")
        self.exclusions = self.database.with_name("exclude.txt")
        for name in (self.archive, self.database):
            (self.source / name).parent.mkdir(parents=True)
        (self.source / self.archive).write_text('{"example":"synthetic"}\n')
        (self.source / self.summary).write_text("A pre-existing summary")
        (self.source / self.exclusions).write_text("excluded-project")
        db = sqlite3.connect(self.source / self.database)
        self.addCleanup(db.close)
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE exchanges(id INTEGER PRIMARY KEY, archive_path TEXT, cwd TEXT);
            CREATE TABLE other_data(embedding BLOB);
            INSERT INTO other_data VALUES(X'2323');
        """)
        db.execute(
            "INSERT INTO exchanges VALUES(?,?,?)",
            (1, str(self.source / self.archive), "original working directory"),
        )
        db.commit()
        self.db = db

    def do(self, action, backup=None):
        home = self.old if action == "export" else self.new
        with contextlib.redirect_stdout(io.StringIO()) as out:
            transfer.run(home, action, backup or self.backup)
        return out.getvalue()

    def test_roundtrip_rebases_index_only_and_keeps_existing_logs(self):
        self.assertTrue(Path(str(self.source / self.database) + "-wal").exists())
        self.do("export")
        self.assertEqual(self.backup.stat().st_mode & 0o077, 0)
        self.do("verify")
        logs = self.destination / "logs"
        logs.mkdir(parents=True)
        self.do("import")
        self.assertTrue(logs.is_dir())
        with contextlib.closing(sqlite3.connect(self.destination / self.database)) as db:
            self.assertEqual(
                db.execute("SELECT archive_path, cwd FROM exchanges").fetchone(),
                (str(self.destination / self.archive), "original working directory"),
            )
            self.assertEqual(db.execute("SELECT embedding FROM other_data").fetchone(), (b"##",))
        self.assertEqual(
            self.db.execute("SELECT archive_path FROM exchanges").fetchone(),
            (str(self.source / self.archive),),
        )
        for name in (self.archive, self.summary, self.exclusions):
            self.assertEqual(
                (self.source / name).read_bytes(), (self.destination / name).read_bytes()
            )
        for action in ("export", "import"):
            with self.assertRaises(ValueError):
                self.do(action)

    def test_import_into_an_empty_home_and_report_missing_archives(self):
        (self.source / self.archive).unlink()
        self.assertIn("missing", self.do("export"))
        self.assertIn("missing", self.do("import"))
        self.assertTrue((self.destination / self.database).is_file())

    def test_tampered_backup_and_link_are_never_installed(self):
        self.do("export")
        summary = self.backup / self.summary
        summary.write_text("updated")
        with self.assertRaises(ValueError):
            self.do("import")
        summary.unlink()
        summary.symlink_to(self.source / self.summary)
        with self.assertRaises(ValueError):
            self.do("verify")
        self.assertFalse(self.destination.exists())

    def test_disappearing_summary_aborts_without_partial_restore(self):
        self.do("export")
        verify = transfer._verify

        def changed_after_verification(package):
            result = verify(package)
            (package / self.summary).unlink()
            return result

        with patch.object(transfer, "_verify", new=changed_after_verification):
            with self.assertRaises(ValueError):
                self.do("import")
        self.assertFalse(self.destination.exists())

    def test_rollback_on_second_directory_failure(self):
        self.do("export")
        logs = self.destination / "logs"
        logs.mkdir(parents=True)
        publish = transfer._publish

        def fail_on_index(source, target):
            if target == self.destination / "conversation-index":
                raise OSError("Simulated drive failure")
            publish(source, target)

        with patch.object(transfer, "_publish", new=fail_on_index):
            with self.assertRaises(OSError):
                self.do("import")
        self.assertEqual(list(self.destination.iterdir()), [logs])

    def test_refuse_sync_lock_and_nested_export(self):
        lock = self.source / "logs/episodic-memory-sync.lock"
        lock.parent.mkdir()
        lock.touch()
        with self.assertRaises(ValueError):
            self.do("export")
        lock.unlink()
        with self.assertRaises(ValueError):
            self.do("export", self.source / "exported")
        self.assertFalse(self.backup.exists())

    def test_refuse_extra_index_files_and_forged_manifest_paths(self):
        self.do("export")
        sidecar = self.backup / "conversation-index/db.sqlite-wal"
        sidecar.touch()
        with self.assertRaises(ValueError):
            self.do("verify")
        sidecar.unlink()
        path = self.backup / "manifest.json"
        manifest = json.loads(path.read_bytes())
        manifest["sha256"]["../other"] = "invalid"
        path.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            self.do("import")
        self.assertFalse(self.destination.exists())

    def test_never_follows_home_config_symlinks(self):
        self.do("export")
        self.new.home.mkdir()
        (self.new.home / ".config").symlink_to(self.backup)
        with self.assertRaises(ValueError):
            self.do("import")
        self.assertFalse((self.backup / "superpowers").exists())

    def test_index_cannot_reference_outside_archives(self):
        self.db.execute(
            "UPDATE exchanges SET archive_path = ?",
            (str(self.source / "conversation-archive/../external"),),
        )
        self.db.commit()
        with self.assertRaises(ValueError):
            self.do("export")
        self.assertFalse(self.backup.exists())

    def test_reject_trigger_on_restore_table(self):
        self.db.execute(
            "CREATE TRIGGER guard AFTER UPDATE ON exchanges BEGIN DELETE FROM other_data; END;"
        )
        self.db.commit()
        with self.assertRaises(ValueError):
            self.do("export")
        self.assertFalse(self.backup.exists())
