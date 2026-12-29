import json
import sqlite3
from contextlib import closing
from pathlib import Path

# queued → running → done | failed; skipped when this computer cannot run the local OCR.
# live: a live capture is still adding frames; its partial result is already readable.
ANALYSIS_STATUSES = {"queued", "running", "done", "failed", "skipped", "live"}


class JobStore:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.database = self.root / "scans.sqlite3"
        # The server and the worker may start at the same time. Take the write lock before
        # inspecting the schema so only one of them adds the new columns.
        with closing(sqlite3.connect(self.database, isolation_level=None, timeout=10)) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._migrate(db)
            except BaseException:
                if db.in_transaction:  # on a full disk SQLite has taken it back already
                    db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    @staticmethod
    def _migrate(db: sqlite3.Connection) -> None:
        db.execute("""
            CREATE TABLE IF NOT EXISTS scans (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('queued', 'running', 'ready', 'failed')
                ),
                error TEXT
            )
        """)
        # Added after the first release; existing local databases gain the columns here.
        columns = {row[1] for row in db.execute("PRAGMA table_info(scans)")}
        for column in ("analysis_status", "analysis_error", "options", "profile"):
            if column not in columns:
                db.execute(f"ALTER TABLE scans ADD COLUMN {column} TEXT")

    def create(self, scan_id: str, filename: str, status: str = "queued", options: dict | None = None,
               profile: str | None = None) -> None:
        """A live capture starts as ready: it has no video for the worker to extract. Options are what
        the user said about the whole recording ({"all_shiny": true}: filmed with the 이로치 search).
        `profile` is the box the scan is for (None: 기본, as for scans made before profiles)."""
        if status not in ("queued", "ready"):
            raise ValueError(status)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute(
                "INSERT INTO scans (id, filename, status, options, profile) VALUES (?, ?, ?, ?, ?)",
                (scan_id, filename, status, json.dumps(options) if options else None,
                 None if profile in (None, "default") else profile),
            )

    def add_options(self, scan_id: str, options: dict) -> None:
        job = self.get(scan_id)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE scans SET options = ? WHERE id = ?",
                       (json.dumps({**job["options"], **options}), scan_id))

    def with_analysis(self, status: str) -> list[str]:
        with closing(sqlite3.connect(self.database)) as db:
            return [row[0] for row in db.execute(
                "SELECT id FROM scans WHERE analysis_status = ? ORDER BY rowid", (status,))]

    def get(self, scan_id: str) -> dict | None:
        with closing(sqlite3.connect(self.database)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
            return _with_options(dict(row)) if row else None

    def claim(self) -> str | None:
        # The selection and the status change must happen in one write transaction.
        with closing(sqlite3.connect(self.database)) as db, db:
            row = db.execute("""
                UPDATE scans SET status = 'running'
                WHERE id = (
                    SELECT id FROM scans WHERE status = 'queued' ORDER BY rowid LIMIT 1
                )
                RETURNING id
            """).fetchone()
            return row[0] if row else None

    def restart(self) -> None:
        """Puts what was being read when the program ended back in line. Only for a program that is sure to be the
        only one at work on this folder (a phone app's Python); a computer's worker may run beside another."""
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE scans SET status = 'queued', error = NULL, analysis_status = NULL, "
                       "analysis_error = NULL WHERE status = 'running' OR analysis_status IN ('queued', 'running') "
                       "OR (status = 'ready' AND analysis_status IS NULL)")

    def fail_unfinished(self, error: str) -> None:
        """What is being read has failed, whatever came in between. For the same programs as restart()."""
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE scans SET status = 'failed', error = ? WHERE status = 'running'", (error,))
            db.execute("UPDATE scans SET analysis_status = 'failed', analysis_error = ? WHERE status = 'ready' "
                       "AND analysis_status IN ('queued', 'running')", (error,))

    def finish(self, scan_id: str, error: str | None = None, notice: str | None = None) -> None:
        """A failed scan keeps its error. A ready scan may keep a notice (e.g. a truncated video)
        in the same column; the API reports it as `notice` and never as a failure. A ready scan is in line for
        its analysis from the same moment: whoever asks before that begins must not take it for one that is done."""
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute(
                "UPDATE scans SET status = ?, error = ?, analysis_status = ? WHERE id = ? AND status = 'running'",
                ("failed" if error else "ready", error or notice, None if error else "queued", scan_id),
            )

    def set_analysis(self, scan_id: str, status: str, error: str | None = None) -> None:
        if status not in ANALYSIS_STATUSES:
            raise ValueError(status)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute(
                "UPDATE scans SET analysis_status = ?, analysis_error = ? WHERE id = ?",
                (status, error, scan_id),
            )

    def all(self, profile: str | None = None) -> list[dict]:
        """Every scan, or only one profile's (기본 also has the scans made before profiles)."""
        with closing(sqlite3.connect(self.database)) as db:
            db.row_factory = sqlite3.Row
            rows = [_with_options(dict(row)) for row in db.execute("SELECT * FROM scans ORDER BY rowid")]
        if profile is None:
            return rows
        return [row for row in rows if (row.get("profile") or "default") == profile]

    def delete(self, scan_id: str) -> None:
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("DELETE FROM scans WHERE id = ?", (scan_id,))

    def frames(self, scan_id: str) -> list[Path]:
        return sorted((self.root / scan_id).glob("frame-*.jpg"))


def _with_options(job: dict) -> dict:
    try:
        options = json.loads(job.get("options") or "{}")
    except ValueError:
        options = {}
    job["options"] = options if isinstance(options, dict) else {}
    return job
