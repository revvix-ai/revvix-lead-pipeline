"""Consistent SQLite snapshots and restart-only workspace recovery."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory


MAX_BACKUP_BYTES = 64 * 1024 * 1024
APPLICATION_ID = 0x52565831  # RVX1
REQUIRED_TABLES = {
    "lead", "setting", "job", "activity", "outbound", "inbox_cursor", "inbox_event",
    "campaign", "campaign_member",
}


def staged_path(store):
    return Path(store.path).with_name("pending-restore.sqlite3")


def snapshot(source, destination, *, mark=False):
    with closing(sqlite3.connect(source)) as live, closing(sqlite3.connect(destination)) as copy:
        live.backup(copy)
        if mark:
            copy.execute("PRAGMA journal_mode=DELETE")
            copy.execute(f"PRAGMA application_id={APPLICATION_ID}")


def download(store):
    with TemporaryDirectory() as directory:
        path = Path(directory) / "revvix.sqlite3"
        snapshot(store.path, path, mark=True)
        return path.read_bytes()


def inspect(path):
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
                raise ValueError("Select a workspace backup downloaded from Revvix.")
            schema = db.execute("SELECT type,name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'").fetchall()
            tables = {name for kind, name, _ in schema if kind == "table"}
            if (tables != REQUIRED_TABLES
                    or any(kind not in {"table", "index"} or (sql and "CREATE VIRTUAL TABLE" in sql.upper())
                           for kind, _, sql in schema)):
                raise ValueError("This backup has an unsupported workspace schema.")
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("This backup did not pass SQLite’s integrity check.")
            return {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in ("lead", "campaign", "outbound", "inbox_event")}
    except sqlite3.Error as error:
        raise ValueError("The file could not be read as a Revvix workspace backup.") from error


def stage(store, data):
    if not data or len(data) > MAX_BACKUP_BYTES or not data.startswith(b"SQLite format 3\0"):
        raise ValueError("Choose a Revvix SQLite backup up to 64 MB.")
    destination = staged_path(store)
    with NamedTemporaryFile(dir=destination.parent, suffix=".sqlite3", delete=False) as upload:
        candidate = Path(upload.name)
        try:
            upload.write(data)
            upload.flush()
            summary = inspect(candidate)
            os.replace(candidate, destination)
        finally:
            candidate.unlink(missing_ok=True)
    return summary


def apply_pending(store):
    """Run after acquiring the listening socket and before starting workers."""
    pending = staged_path(store)
    if not pending.exists():
        return
    inspect(pending)
    live = Path(store.path)
    if live.exists():
        with NamedTemporaryFile(dir=live.parent, prefix="pre-restore-", suffix=".sqlite3", delete=False) as safety:
            snapshot(live, Path(safety.name), mark=True)
    # Sanitize the restore copy before replacing live records. A restored outbox
    # can predate sends already accepted by the real provider.
    with TemporaryDirectory(dir=live.parent) as directory:
        safe = Path(directory) / "restored.sqlite3"
        snapshot(pending, safe)
        with closing(sqlite3.connect(safe)) as db, db:
            db.execute("INSERT OR REPLACE INTO setting VALUES('mail_paused','yes')")
            db.execute("INSERT OR REPLACE INTO setting VALUES('initialized','yes')")
            db.execute("""UPDATE outbound SET state='Cancelled',detail='Cancelled on restore · review mailbox history'
                          WHERE state IN ('Queued','Deferred')""")
            db.execute("""UPDATE outbound SET state='Uncertain',detail='Interrupted before backup · check mailbox history'
                          WHERE state='Sending'""")
            db.execute("DELETE FROM inbox_cursor")
            db.execute("INSERT OR REPLACE INTO setting VALUES('restored_at',?)",
                       (datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),))
        snapshot(safe, live)
    pending.unlink()
