"""Approved personal box with revision history (spec v1.2 sections 4.2, 6 and 10).

Only values the user approved are stored here. Each approval of a scan candidate is recorded
once, so a double click or retry cannot create a second entry. Updating an existing entry keeps
its UUID and management code, bumps the revision and stores the previous values. Fields that a
new observation did not read keep their previous values instead of being cleared.

Management codes count up within each species and are shown with two digits (마기라스 01, 02; 100
and up use three), so the nickname the user types stays short: 마기라스01. A number is never given out
twice in the same species: removed entries keep theirs, and an entry whose species changes keeps its
old number reserved.

Numbers are given only where same-species entries must be told apart (spec 6.3, user decision
2026-12-01): never automatically to a species that evolves further (미뇽, 멜탄), and to the others once
the box holds two or more of the species, the first one included. Numbers already given are kept.
"""
import json
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from ..gamedata import reference as reference_data
from ..scan.fields import nickname_code
from ..gamedata.forms import display_name

DATABASE = "box.sqlite3"
# PRAGMA user_version once the numbering rule has been applied to the whole box: 2 = numbers only
# where needed (2026-12-01). A box or restored backup below it is settled once when opened.
NUMBERING = 2
SCHEMA = """
CREATE TABLE IF NOT EXISTS pokemon (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,  -- insertion order
    id TEXT NOT NULL UNIQUE,
    revision INTEGER NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS revisions (
    pokemon_id TEXT NOT NULL REFERENCES pokemon(id),
    revision INTEGER NOT NULL,
    change TEXT NOT NULL CHECK (change IN ('created', 'updated', 'deleted')),
    before TEXT,
    after TEXT,
    source TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (pokemon_id, revision)
);
CREATE TABLE IF NOT EXISTS codes (
    species TEXT NOT NULL,  -- '' while the species is unknown
    number INTEGER NOT NULL,
    pokemon_id TEXT NOT NULL REFERENCES pokemon(id),
    current INTEGER NOT NULL,  -- 1 for the entry's code, 0 for a reserved earlier one
    PRIMARY KEY (species, number)
);
CREATE TABLE IF NOT EXISTS candies (
    family TEXT PRIMARY KEY,  -- the species the candy is named after: 애버라스 for 마기라스
    candy INTEGER,
    xl INTEGER,
    energy INTEGER,
    energy_kind TEXT,  -- 메가 or 원시
    updated_at TEXT NOT NULL,
    source TEXT
);
CREATE TABLE IF NOT EXISTS account (
    key TEXT PRIMARY KEY,  -- stardust and the other ITEMS
    value INTEGER,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS growth_plan (  -- 육성 목표 (growth.py): one plan, kept with the box
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    scan_id TEXT NOT NULL,
    individual INTEGER NOT NULL,
    pokemon_id TEXT NOT NULL REFERENCES pokemon(id),
    revision INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (scan_id, individual)
);
"""


# Every read joins the entry's current code.
SELECT = ("SELECT p.*, c.number AS code_number FROM pokemon p "
          "LEFT JOIN codes c ON c.pokemon_id = p.id AND c.current = 1")
# "01", "1", "001", and the earlier "PK1" / "PK0001" all name number 1.
CODE = re.compile(r"(?:PK)?\s?(\d{1,4})", re.IGNORECASE)


def code(number: int | None) -> str | None:
    return f"{number:02d}" if number else None


def code_number(value: str | None) -> int | None:
    match = CODE.fullmatch((value or "").strip())
    return int(match[1]) if match and int(match[1]) > 0 else None


# Fields the box page edits directly. They are replaced as a whole, so the user can clear a wrong
# value; other fields (mega record, max moves, approval history) stay as they are.
EDITABLE = ("species", "dex", "form", "form_name", "nickname", "mega_level", "mega_evolved", "mega_evolved_kinds",
            "mega_move_off", "shiny", "lucky", "background", "shadow", "max_state", "max_moves",
            "cp", "max_hp", "cp_source", "iv", "level", "moves", "fusion")


SENT_ONLY = ("max_moves", "mega_evolved", "mega_evolved_kinds", "mega_move_off")

# Account-wide items that power up or improve a Pokémon, kept in the account table. Stardust is
# also read on screen when a scan is saved; the others are typed in by hand on the box page.
ITEMS = {
    "stardust": "별의모래",
    "rare_candy": "이상한 사탕",
    "rare_candy_xl": "이상한 사탕XL",
    "fast_tm": "기술머신 노말",
    "charged_tm": "기술머신 스페셜",
    "elite_fast_tm": "대단한 기술머신 노말",
    "elite_charged_tm": "대단한 기술머신 스페셜",
    "max_particles": "다이맥스 입자",
}
ITEM_LIMIT = 999_999_999


class Conflict(Exception):
    """The entry changed or was removed since the client read it."""


class CodeTaken(Exception):
    """Another entry of the species holds the number; it can be swapped when the user agrees."""

    def __init__(self, holder: dict):
        super().__init__(f"{holder.get('species') or ''} {holder['code']}번은 다른 개체가 쓰고 있습니다.")
        self.holder = holder


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def merge(old: dict, new: dict) -> dict:
    """Overlay newly approved values; a missing reading never erases an existing value."""
    merged = dict(old)
    for key, value in new.items():
        if value is None or value == [] or value == {}:
            continue
        if key == "moves":
            moves = dict(old.get("moves") or {})
            if value.get("fast"):
                moves["fast"] = value["fast"]
            if value.get("charged"):
                moves["charged"] = value["charged"]
            merged["moves"] = moves
        else:
            merged[key] = value
    return merged


class BoxStore:
    def __init__(self, data_dir: Path, reference_loader=None):
        """`reference_loader` returns the game data that tells which species evolve further; by
        default it is read from this folder or, for a profile's folder, from the data folder above."""
        self.database = data_dir.resolve() / DATABASE
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._loader = reference_loader
        folder = self.database.parent
        self._reference_roots = [folder] + ([folder.parent.parent] if folder.parent.name == "profiles" else [])
        self._cached: tuple[object, object] = (None, None)
        # CREATE TABLE IF NOT EXISTS is safe when the server and the worker start together.
        with closing(sqlite3.connect(self.database, timeout=10)) as db:
            db.executescript(SCHEMA)
        self._assign_missing()

    def _reference(self):
        """The game data for the numbering rule, or None (then no species counts as evolving)."""
        if self._loader is not None:
            return self._loader()
        for base in self._reference_roots:
            pointer = reference_data.root(base) / "current"
            try:
                folder = reference_data.root(base) / pointer.read_text(encoding="utf-8").strip()
                stamp = (str(folder), (folder / reference_data.DERIVED).stat().st_mtime_ns)
            except OSError:
                continue
            if self._cached[0] != stamp:
                try:
                    self._cached = (stamp, reference_data.load(base))
                except (OSError, ValueError, KeyError):
                    self._cached = (stamp, None)
            return self._cached[1]
        return None

    def _assign_missing(self) -> None:
        """Apply the numbering rule once to a box from before it (or a restored older backup)."""
        with closing(sqlite3.connect(self.database, timeout=10)) as db:
            db.executescript(SCHEMA)
            (version,) = db.execute("PRAGMA user_version").fetchone()
        if version >= NUMBERING:
            return
        data = self._reference()
        with self._write(assign=False) as db:
            species = [row[0] for row in db.execute(
                "SELECT DISTINCT json_extract(data, '$.species') FROM pokemon WHERE deleted_at IS NULL")]
            for name in species:
                self._settle(db, name, data)
            db.execute(f"PRAGMA user_version = {NUMBERING}")

    @staticmethod
    def _settle(db, species: str | None, data) -> list[str]:
        """Give numbers where the rule needs them: two or more entries of a species that does not
        evolve further, each one without a number takes the species' next one (in saving order).
        Numbers are never taken away. Returns the ids that got one."""
        if not species:
            return []
        rows = db.execute(f"{SELECT} WHERE p.deleted_at IS NULL AND json_extract(p.data, '$.species') = ? "
                          "ORDER BY p.seq", (species,)).fetchall()
        counted = [row for row in rows
                   if not (data is not None and data.can_evolve(species, json.loads(row["data"]).get("form")))]
        if len(counted) < 2:
            return []
        given = []
        for row in counted:
            if row["code_number"] is None:
                (last,) = db.execute("SELECT COALESCE(MAX(number), 0) FROM codes WHERE species = ?",
                                     (species,)).fetchone()
                db.execute("INSERT INTO codes VALUES (?, ?, ?, 1)", (species, last + 1, row["id"]))
                given.append(row["id"])
        return given

    @staticmethod
    def _take_nickname_number(db, pokemon_id: str, species: str | None) -> bool:
        """An entry without a number takes the one in its game nickname (가이오가07 -> 07) while that
        number was never used in the species, so a box started over keeps the nicknames already
        typed in the game (2026-12-01). A used or reserved number is left to the user."""
        row = db.execute("SELECT data FROM pokemon WHERE id = ?", (pokemon_id,)).fetchone()
        nickname = json.loads(row["data"]).get("nickname") if row else None
        number = nickname_code(nickname, species) if nickname and species else None
        if number is None or db.execute("SELECT 1 FROM codes WHERE species = ? AND number = ?",
                                        (species, number)).fetchone():
            return False
        db.execute("INSERT INTO codes VALUES (?, ?, ?, 1)", (species, number, pokemon_id))
        return True

    def _place(self, db, pokemon_id: str, species: str | None) -> list[dict]:
        """After saving an entry: a number of another species stays reserved, then the rule runs for
        its species. Returns the entries that got a number (this one or an earlier one)."""
        current = db.execute("SELECT species FROM codes WHERE pokemon_id = ? AND current = 1",
                             (pokemon_id,)).fetchone()
        if current is not None and current["species"] != (species or ""):
            db.execute("UPDATE codes SET current = 0 WHERE pokemon_id = ?", (pokemon_id,))
            current = None
        given = []
        if current is None and self._take_nickname_number(db, pokemon_id, species):
            given.append(pokemon_id)
        given += self._settle(db, species, self._reference())
        return [{"id": row["id"], "species": json.loads(row["data"]).get("species"), "code": code(row["code_number"])}
                for row in (db.execute(f"{SELECT} WHERE p.id = ?", (pid,)).fetchone() for pid in given)]

    @contextmanager
    def _write(self, assign: bool = True):
        if assign:  # the database file may have been replaced by a restore
            self._assign_missing()
        with closing(sqlite3.connect(self.database, isolation_level=None, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                if db.in_transaction:  # on a full disk SQLite has taken it back already
                    db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    def _read(self):
        self._assign_missing()
        db = sqlite3.connect(self.database)
        db.row_factory = sqlite3.Row
        return closing(db)

    @staticmethod
    def _entry(row: sqlite3.Row) -> dict:
        data = json.loads(row["data"])
        if data.get("dex") and data.get("form"):  # form labels added later apply to saved entries too
            data["form_name"] = display_name(data["dex"], data["form"]) or data.get("form_name")
        return {
            "id": row["id"],
            "code": code(row["code_number"]),
            "revision": row["revision"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            **data,
        }

    def record_resources(self, resources: dict, source: dict) -> None:
        """Keep the latest candy, XL, energy and stardust read on screen. A value that was not read
        keeps the saved one."""
        stamp = now()
        with self._write() as db:
            family = resources.get("family")
            if family:
                old = db.execute("SELECT * FROM candies WHERE family = ?", (family,)).fetchone()
                pick = lambda key: resources.get(key) if resources.get(key) is not None else (old[key] if old else None)
                db.execute("INSERT OR REPLACE INTO candies VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (family, pick("candy"), pick("xl"), pick("energy"), pick("energy_kind"), stamp,
                            json.dumps(source, ensure_ascii=False)))
            if resources.get("stardust") is not None:
                db.execute("INSERT OR REPLACE INTO account VALUES ('stardust', ?, ?)", (resources["stardust"], stamp))

    def set_candy(self, family: str, values: dict) -> dict:
        """Correct a family's candy by hand. Only the fields sent change; an empty value clears one."""
        family = (family or "").strip()
        if not family or len(family) > 20:
            raise ValueError("사탕 이름을 확인하세요.")
        clean = {}
        for key in ("candy", "xl", "energy"):
            if key not in values:
                continue
            value = values[key]
            if value in (None, ""):
                clean[key] = None
            elif isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 9_999_999:
                clean[key] = value
            elif isinstance(value, str) and value.strip().isdigit() and int(value) <= 9_999_999:
                clean[key] = int(value)
            else:
                raise ValueError("사탕 수는 0 이상의 숫자로 입력하세요.")
        if "energy_kind" in values:
            if values["energy_kind"] not in (None, "", "메가", "원시"):
                raise ValueError("에너지 종류가 올바르지 않습니다.")
            clean["energy_kind"] = values["energy_kind"] or None
        with self._write() as db:
            old = db.execute("SELECT * FROM candies WHERE family = ?", (family,)).fetchone()
            pick = lambda key: clean[key] if key in clean else (old[key] if old else None)
            db.execute("INSERT OR REPLACE INTO candies VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (family, pick("candy"), pick("xl"), pick("energy"), pick("energy_kind"), now(),
                        json.dumps({"kind": "manual_edit"})))
        return self.candies()["candies"][family]

    def set_items(self, values: dict) -> dict:
        """Correct the account items by hand. Only the keys sent change; an empty value clears one."""
        if not isinstance(values, dict) or not values:
            raise ValueError("입력한 값이 없습니다.")
        clean = {}
        for key, value in values.items():
            if key not in ITEMS:
                raise ValueError(f"모르는 항목입니다: {key}")
            if isinstance(value, str):
                value = value.strip().replace(",", "")
            if value in (None, ""):
                clean[key] = None
            elif isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= ITEM_LIMIT:
                clean[key] = value
            elif isinstance(value, str) and value.isdigit() and int(value) <= ITEM_LIMIT:
                clean[key] = int(value)
            else:
                raise ValueError(f"{ITEMS[key]}은(는) 0 이상의 숫자로 입력하세요.")
        stamp = now()
        with self._write() as db:
            for key, value in clean.items():
                if value is None:
                    db.execute("DELETE FROM account WHERE key = ?", (key,))
                else:
                    db.execute("INSERT OR REPLACE INTO account VALUES (?, ?, ?)", (key, value, stamp))
        return self.candies()["items"]

    def candies(self) -> dict:
        with self._read() as db:
            rows = db.execute("SELECT * FROM candies ORDER BY family").fetchall()
            account = {row["key"]: row for row in db.execute("SELECT * FROM account").fetchall()}
        items = {key: {"value": account[key]["value"], "updated_at": account[key]["updated_at"]}
                 for key in ITEMS if key in account}
        return {"candies": {row["family"]: {key: row[key]
                                               for key in ("candy", "xl", "energy", "energy_kind", "updated_at")}
                            for row in rows},
                "stardust": items.get("stardust"),
                "items": items,
                "item_names": ITEMS}

    def growth_plan(self) -> dict | None:
        """The stored 육성 목표 (growth.normalize's shape) with when it was saved, or None."""
        with self._read() as db:
            row = db.execute("SELECT data, updated_at FROM growth_plan WHERE id = 1").fetchone()
        return {**json.loads(row["data"]), "updated_at": row["updated_at"]} if row else None

    def set_growth_plan(self, plan: dict | None) -> None:
        """Replace the 육성 목표 (None removes it). The plan is checked by growth.normalize first."""
        with self._write(assign=False) as db:
            if plan is None:
                db.execute("DELETE FROM growth_plan")
            else:
                data = {key: value for key, value in plan.items() if key != "updated_at"}
                db.execute("INSERT OR REPLACE INTO growth_plan VALUES (1, ?, ?)",
                           (json.dumps(data, ensure_ascii=False), now()))

    def saved_counts(self) -> dict[str, int]:
        """How many candidates of each scan were saved to the box (removed entries included)."""
        with self._read() as db:
            return dict(db.execute("SELECT scan_id, COUNT(*) FROM approvals GROUP BY scan_id").fetchall())

    def approval(self, scan_id: str, individual: int) -> dict | None:
        with self._read() as db:
            row = db.execute(
                f"SELECT a.revision AS approved_revision, r.change AS approved_change, r.source AS approved_source, "
                f"x.* FROM approvals a JOIN ({SELECT}) x ON x.id = a.pokemon_id "
                "LEFT JOIN revisions r ON r.pokemon_id = a.pokemon_id AND r.revision = a.revision "
                "WHERE a.scan_id = ? AND a.individual = ?",
                (scan_id, individual),
            ).fetchone()
        if row is None:
            return None
        source = json.loads(row["approved_source"]) if row["approved_source"] else {}
        return {"pokemon_id": row["id"], "code": code(row["code_number"]),
                "species": json.loads(row["data"]).get("species"),
                "revision": row["approved_revision"], "deleted": row["deleted_at"] is not None,
                "change": row["approved_change"], "auto": source.get("kind") == "auto_save",
                # Undo is offered while nothing changed the entry after this save.
                "undoable": row["deleted_at"] is None and row["revision"] == row["approved_revision"]}

    def undo_approval(self, scan_id: str, individual: int) -> dict:
        """Take back one save of a scan candidate while the entry is unchanged since: a new entry is
        removed (its number stays reserved), an update gets its earlier values back. The candidate
        can then be saved again. History keeps both steps."""
        stamp = now()
        with self._write() as db:
            approval = db.execute("SELECT * FROM approvals WHERE scan_id = ? AND individual = ?",
                                  (scan_id, individual)).fetchone()
            if approval is None:
                raise Conflict("저장 기록이 없는 후보입니다.")
            row = db.execute(f"{SELECT} WHERE p.id = ?", (approval["pokemon_id"],)).fetchone()
            if row is None or row["deleted_at"] is not None or row["revision"] != approval["revision"]:
                raise Conflict("저장한 뒤에 바뀌었거나 제거된 개체라 되돌리지 않습니다. 내 박스에서 고치세요.")
            saved = db.execute("SELECT * FROM revisions WHERE pokemon_id = ? AND revision = ?",
                               (row["id"], approval["revision"])).fetchone()
            revision = row["revision"] + 1
            source = json.dumps({"kind": "undo_approval", "scan_id": scan_id, "individual": individual},
                                ensure_ascii=False)
            if saved["change"] == "created":
                db.execute("UPDATE pokemon SET revision = ?, deleted_at = ?, updated_at = ? WHERE id = ?",
                           (revision, stamp, stamp, row["id"]))
                db.execute("INSERT INTO revisions VALUES (?, ?, 'deleted', ?, NULL, ?, ?)",
                           (row["id"], revision, row["data"], source, stamp))
                result = "removed"
            else:
                db.execute("UPDATE pokemon SET revision = ?, data = ?, updated_at = ? WHERE id = ?",
                           (revision, saved["before"], stamp, row["id"]))
                self._place(db, row["id"], json.loads(saved["before"]).get("species"))
                db.execute("INSERT INTO revisions VALUES (?, ?, 'updated', ?, ?, ?, ?)",
                           (row["id"], revision, row["data"], saved["before"], source, stamp))
                result = "restored"
            db.execute("DELETE FROM approvals WHERE scan_id = ? AND individual = ?", (scan_id, individual))
            return {"pokemon_id": row["id"], "result": result}

    def add(self, values: dict, note: str | None = None) -> dict:
        """A new entry typed in by hand (no scan). It gets a number when the rule needs one;
        `numbered` lists every entry that got one (an earlier entry of the species too)."""
        stamp = now()
        with self._write() as db:
            pokemon_id = str(uuid.uuid4())
            after = merge({}, values)
            db.execute("INSERT INTO pokemon (id, revision, data, created_at, updated_at) VALUES (?, 1, ?, ?, ?)",
                       (pokemon_id, json.dumps(after, ensure_ascii=False), stamp, stamp))
            numbered = self._place(db, pokemon_id, after.get("species"))
            db.execute("INSERT INTO revisions VALUES (?, 1, 'created', NULL, ?, ?, ?)",
                       (pokemon_id, json.dumps(after, ensure_ascii=False),
                        json.dumps({"kind": "manual_add", "note": note}, ensure_ascii=False), stamp))
            return {**self._entry(db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()),
                    "numbered": numbered}

    def approve(self, scan_id: str, individual: int, values: dict, source: dict,
                target: str | None = None, expected_revision: int | None = None) -> dict:
        """Create a new entry, or update `target` when given. Returns the stored entry.

        Repeating the same (scan_id, individual) returns the earlier result with duplicate=True.
        `numbered` lists the entries that got a management number with this save.
        """
        stamp = now()
        with self._write() as db:
            done = db.execute(
                "SELECT pokemon_id FROM approvals WHERE scan_id = ? AND individual = ?",
                (scan_id, individual),
            ).fetchone()
            if done is not None:
                row = db.execute(f"{SELECT} WHERE p.id = ?", (done["pokemon_id"],)).fetchone()
                return {**self._entry(row), "duplicate": True, "numbered": []}
            if target is None:
                pokemon_id, revision, before = str(uuid.uuid4()), 1, None
                after = merge({}, values)
                db.execute(
                    "INSERT INTO pokemon (id, revision, data, created_at, updated_at) VALUES (?, 1, ?, ?, ?)",
                    (pokemon_id, json.dumps(after, ensure_ascii=False), stamp, stamp),
                )
                numbered = self._place(db, pokemon_id, after.get("species"))
                change = "created"
            else:
                row = db.execute(f"{SELECT} WHERE p.id = ?", (target,)).fetchone()
                if row is None or row["deleted_at"] is not None:
                    raise Conflict("갱신할 개체가 박스에 없습니다.")
                if expected_revision is not None and row["revision"] != expected_revision:
                    raise Conflict("다른 곳에서 먼저 갱신된 개체입니다. 최신 값을 다시 확인하세요.")
                pokemon_id, revision = target, row["revision"] + 1
                before = json.loads(row["data"])
                after = merge(before, values)
                db.execute(
                    "UPDATE pokemon SET revision = ?, data = ?, updated_at = ? WHERE id = ?",
                    (revision, json.dumps(after, ensure_ascii=False), stamp, pokemon_id),
                )
                numbered = self._place(db, pokemon_id, after.get("species"))
                change = "updated"
            db.execute(
                "INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?)",
                (pokemon_id, revision, change,
                 json.dumps(before, ensure_ascii=False) if before is not None else None,
                 json.dumps(after, ensure_ascii=False), json.dumps(source, ensure_ascii=False), stamp),
            )
            db.execute("INSERT INTO approvals VALUES (?, ?, ?, ?, ?)",
                       (scan_id, individual, pokemon_id, revision, stamp))
            row = db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()
            return {**self._entry(row), "duplicate": False, "numbered": numbered}

    def sole(self, species: str | None) -> dict | None:
        """The box's only entry of this species, if there is exactly one (spec 6.3: an entry without
        a number is found by its species)."""
        entries = self.list(species) if species else []
        return entries[0] if len(entries) == 1 else None

    def list(self, species: str | None = None) -> list[dict]:
        with self._read() as db:
            rows = db.execute(f"{SELECT} WHERE p.deleted_at IS NULL ORDER BY p.seq").fetchall()
        entries = [self._entry(row) for row in rows]
        if species:
            entries = [entry for entry in entries if entry.get("species") == species]
        return entries

    def number_free(self, species: str | None, value: str | None) -> bool:
        """Whether a new entry of this species can take this number from its nickname: never used
        in the species, not even by a removed entry or one whose species was corrected since."""
        number = code_number(value)
        if number is None or not species:
            return False
        with self._read() as db:
            return db.execute("SELECT 1 FROM codes WHERE species = ? AND number = ?",
                              (species, number)).fetchone() is None

    def by_code(self, species: str | None, value: str | None) -> dict | None:
        """The entry holding this code in this species, including removed ones (codes are never reused)."""
        number = code_number(value)
        if number is None or not species:
            return None
        with self._read() as db:
            row = db.execute(f"{SELECT} WHERE c.species = ? AND c.number = ?", (species, number)).fetchone()
        if row is None:
            return None
        return {**self._entry(row), "deleted": row["deleted_at"] is not None}

    def get(self, pokemon_id: str) -> dict | None:
        with self._read() as db:
            row = db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()
            if row is None or row["deleted_at"] is not None:
                return None
            revisions = db.execute(
                "SELECT * FROM revisions WHERE pokemon_id = ? ORDER BY revision DESC", (pokemon_id,)
            ).fetchall()
        entry = self._entry(row)
        entry["revisions"] = [
            {"revision": r["revision"], "change": r["change"], "created_at": r["created_at"],
             "before": json.loads(r["before"]) if r["before"] else None,
             "after": json.loads(r["after"]) if r["after"] else None,
             "source": json.loads(r["source"]) if r["source"] else None}
            for r in revisions
        ]
        return entry

    def edit(self, pokemon_id: str, values: dict, expected_revision: int, note: str | None = None) -> dict:
        """Replace the editable fields after checking the revision; history keeps the old values."""
        stamp = now()
        with self._write() as db:
            row = db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()
            if row is None or row["deleted_at"] is not None:
                raise Conflict("박스에 없는 개체입니다.")
            if row["revision"] != expected_revision:
                raise Conflict("다른 곳에서 먼저 갱신된 개체입니다. 최신 값을 다시 확인하세요.")
            before = json.loads(row["data"])
            # 맥스기술 and the mega choices are replaced only when sent (the edit form sends them; other
            # callers keep them).
            after = {**before, **{key: values.get(key) for key in EDITABLE if key not in SENT_ONLY or key in values}}
            revision = row["revision"] + 1
            db.execute("UPDATE pokemon SET revision = ?, data = ?, updated_at = ? WHERE id = ?",
                       (revision, json.dumps(after, ensure_ascii=False), stamp, pokemon_id))
            numbered = self._place(db, pokemon_id, after.get("species"))
            db.execute(
                "INSERT INTO revisions VALUES (?, ?, 'updated', ?, ?, ?, ?)",
                (pokemon_id, revision, json.dumps(before, ensure_ascii=False),
                 json.dumps(after, ensure_ascii=False),
                 json.dumps({"kind": "manual_edit", "note": note}, ensure_ascii=False), stamp),
            )
            row = db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()
            return {**self._entry(row), "numbered": numbered}

    def set_flags(self, pokemon_ids: "list[str]", flag: str, value: bool, source: dict) -> "list[dict]":
        """Set one yes/no mark (이로치, 반짝반짝, 그림자, 배경) on several entries at once, as read from
        the game's box list searched for it. Entries already marked are left alone; every change is a
        revision with `source`, so it shows in the history and can be put back by hand."""
        if flag not in ("shiny", "lucky", "shadow", "background") or not isinstance(value, bool):
            raise ValueError("표시할 항목이 올바르지 않습니다.")
        stamp, changed = now(), []
        with self._write() as db:
            for pokemon_id in dict.fromkeys(pokemon_ids):
                row = db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()
                if row is None or row["deleted_at"] is not None:
                    continue
                before = json.loads(row["data"])
                if bool(before.get(flag)) == value:
                    continue
                after = {**before, flag: value}
                revision = row["revision"] + 1
                db.execute("UPDATE pokemon SET revision = ?, data = ?, updated_at = ? WHERE id = ?",
                           (revision, json.dumps(after, ensure_ascii=False), stamp, pokemon_id))
                db.execute("INSERT INTO revisions VALUES (?, ?, 'updated', ?, ?, ?, ?)",
                           (pokemon_id, revision, json.dumps(before, ensure_ascii=False),
                            json.dumps(after, ensure_ascii=False), json.dumps(source, ensure_ascii=False), stamp))
                changed.append(self._entry(db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()))
        return changed

    def set_code(self, pokemon_id: str, number: int, expected_revision: int, swap: bool = False) -> dict:
        """Give the entry another number within its species, chosen by the user.

        A number reserved by a removed or re-classified entry may be chosen on purpose. A number another
        entry holds raises CodeTaken unless swap is True, in which case that entry takes the old number.
        The old number stays reserved, so it is not handed out automatically later. Both entries get a
        new revision that records the change.
        """
        if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= 999:
            raise ValueError("관리 번호는 1~999 사이로 입력하세요.")
        stamp = now()
        with self._write() as db:
            row = db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()
            if row is None or row["deleted_at"] is not None:
                raise Conflict("박스에 없는 개체입니다.")
            if row["revision"] != expected_revision:
                raise Conflict("다른 곳에서 먼저 갱신된 개체입니다. 최신 값을 다시 확인하세요.")
            species = json.loads(row["data"]).get("species") or ""
            old = row["code_number"]
            if old == number:
                return self._entry(row)
            target = db.execute("SELECT * FROM codes WHERE species = ? AND number = ?", (species, number)).fetchone()
            holder = None
            if target is not None and target["current"] == 1:
                holder = db.execute(f"{SELECT} WHERE p.id = ?", (target["pokemon_id"],)).fetchone()
                if not swap:
                    raise CodeTaken({**self._entry(holder), "deleted": holder["deleted_at"] is not None})
                if old is None:
                    raise Conflict("이 개체에 번호가 없어 맞바꿀 수 없습니다.")
                # Swap the two holders of the rows; both rows stay current.
                db.execute("UPDATE codes SET pokemon_id = ? WHERE species = ? AND number = ?",
                           (holder["id"], species, old))
                db.execute("UPDATE codes SET pokemon_id = ? WHERE species = ? AND number = ?",
                           (pokemon_id, species, number))
            else:
                db.execute("UPDATE codes SET current = 0 WHERE pokemon_id = ? AND current = 1", (pokemon_id,))
                if target is not None:  # a reserved number, chosen on purpose
                    db.execute("UPDATE codes SET pokemon_id = ?, current = 1 WHERE species = ? AND number = ?",
                               (pokemon_id, species, number))
                else:
                    db.execute("INSERT INTO codes VALUES (?, ?, ?, 1)", (species, number, pokemon_id))
            changes = [(row, old, number)] + ([(holder, number, old)] if holder is not None else [])
            for changed, before, after in changes:
                revision = changed["revision"] + 1
                db.execute("UPDATE pokemon SET revision = ?, updated_at = ? WHERE id = ?",
                           (revision, stamp, changed["id"]))
                db.execute("INSERT INTO revisions VALUES (?, ?, 'updated', ?, ?, ?, ?)",
                           (changed["id"], revision, changed["data"], changed["data"],
                            json.dumps({"kind": "code_change", "from": code(before), "to": code(after),
                                        "swapped": holder is not None}, ensure_ascii=False), stamp))
            return self._entry(db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone())

    def delete(self, pokemon_id: str, expected_revision: int) -> None:
        """Remove from the box but keep the row, history and code reservation."""
        stamp = now()
        with self._write() as db:
            row = db.execute(f"{SELECT} WHERE p.id = ?", (pokemon_id,)).fetchone()
            if row is None or row["deleted_at"] is not None:
                raise Conflict("이미 박스에 없는 개체입니다.")
            if row["revision"] != expected_revision:
                raise Conflict("다른 곳에서 먼저 갱신된 개체입니다. 최신 값을 다시 확인하세요.")
            revision = row["revision"] + 1
            db.execute("UPDATE pokemon SET revision = ?, deleted_at = ?, updated_at = ? WHERE id = ?",
                       (revision, stamp, stamp, pokemon_id))
            db.execute("INSERT INTO revisions VALUES (?, ?, 'deleted', ?, NULL, NULL, ?)",
                       (pokemon_id, revision, row["data"], stamp))
