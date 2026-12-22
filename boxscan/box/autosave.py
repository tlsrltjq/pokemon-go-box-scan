"""Automatic saving of scan candidates (optional, off by default).

The user asked (2026-11-27) to stop approving every candidate by hand: candidates that pass the
rules are saved on their own, and only doubtful ones are listed for a check. The rules are the ones
`accuracy` measures (`accuracy.gate`), plus checks against the box:

- a management number in the nickname picks the entry to update; the update is held for a check
  when the number has no entry, the entry was removed, or the values differ (species, IV, lower CP);
- without a number, the species' only box entry with the same IV is updated (auto-save/2, 2026-12-01:
  such entries usually have no number, spec 6.3); with more entries of the species, one of the same
  IV holds it for a check (an update or a second Pokémon cannot be told apart); otherwise it is
  saved as a new entry;
- two candidates of one scan with the same species, IV and HP are held (one Pokémon split in two);
- a candidate with no move read at all (passed with only its CP and IV) needs none (auto-save/3).
- a nickname number missing from the box is saved as new and keeps that number while the species never
  used it, unless an entry of the same species and IV exists (auto-save/4: a box started over);
- the mega level is saved with the rest; an icon too close to full to tell, or a level lower than the
  box's, holds the candidate (auto-save/5, 2026-12-22).

Saving goes through the same `BoxStore.approve` as a manual save, with `kind: auto_save` and the
rule version in the history, and can be undone while the entry is unchanged
(`BoxStore.undo_approval`). With the setting off nothing is saved automatically; the scan page
still shows which candidates pass and can save them with one press.
"""
import json
import sys
import traceback
from pathlib import Path

from . import accuracy, evolution, review
from ..scan.analysis import RESULT

RULE_VERSION = "auto-save/5"
SETTINGS = "settings.json"


def enabled(root: Path) -> bool:
    try:
        return json.loads((root / SETTINGS).read_text(encoding="utf-8")).get("auto_save") is True
    except (OSError, ValueError, AttributeError):
        return False


def set_enabled(root: Path, value: bool) -> None:
    path = root / SETTINGS
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
        settings = settings if isinstance(settings, dict) else {}
    except (OSError, ValueError):
        settings = {}
    settings["auto_save"] = bool(value)
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    partial.replace(path)


def mega_level(individual: dict) -> int | None:
    """From the icons on the detail screen, else from a "+" move's bonus while mega evolved. An unsure
    reading gives none, so that a save keeps the box's level, and so does 0 (never mega evolved: the box
    leaves the level empty then)."""
    icons = individual.get("mega_level")
    if icons:
        return None if icons.get("unsure") else icons["value"] or None
    return ((individual.get("moves") or {}).get("mega_plus") or {}).get("mega_level")


def raw_values(individual: dict) -> dict:
    """The values the review form is prefilled with (scan.js candidateValues), as sent on save."""
    moves = individual.get("moves") or {}
    value = lambda key: (individual.get(key) or {}).get("value")
    name = lambda move: (move.get("name") or move.get("value")) if move else None
    plus = moves.get("mega_plus")
    ivs = [a["iv"] for a in individual.get("appraisals", []) if a.get("iv")]
    return {
        "species": value("species"), "cp": value("cp"), "max_hp": value("max_hp"),
        "iv": ivs[-1] if ivs else None,
        "fast_move": name(moves.get("fast")),
        "charged_moves": [n for n in map(name, moves.get("charged") or []) if n],
        "lucky": value("lucky") is True, "background": value("background") is True,
        "shadow": value("shadow") is True,
        "max_state": value("max_state") or None,
        "temp_evolution": (individual.get("state") or {}).get("temp_evolution"),
        "max_moves": individual.get("max_moves") or [],
        "mega_move": (plus.get("name") or f"{plus['value']}+") if plus else None,
        "mega_level": mega_level(individual),
        "nickname": value("nickname"),
        "form": individual.get("form_from_types"),  # the form the type label picked (캐스퐁 태양의 모습)
        # Shiny only from a recording the user marked as all shiny; otherwise None keeps the saved value.
        "shiny": True if value("shiny") is True else None,
    }


def match_target(individual: dict, box, values: dict | None = None, entries: list[dict] | None = None) -> dict | None:
    """Spec 6.3: which box entry a candidate updates, the same for the review card's suggestion and the
    automatic save (before 2026-12-09 these were two copies, api._code_match and plan(), and the card used the
    species as read where the save used the normalized one). The management code from the nickname is
    counted within the species. The species and IV are the normalized values when given, else as read.
    Without a code, the species' only entry is picked when its IV is the same.

    Returns None (nothing to suggest) or {"status", "code", "species", "entry"}, status being match,
    deleted, not_found (with "free": the number was never used in the species), species_unknown or sole.
    entries (the box's list) saves a query per candidate when the caller has it."""
    code = (individual.get("code") or {}).get("value")
    species = (values or {}).get("species") or (individual.get("species") or {}).get("value")
    iv = (values or {}).get("iv") or raw_values(individual)["iv"]
    if code:
        if not species:
            return {"status": "species_unknown", "code": code, "species": None, "entry": None}
        entry = box.by_code(species, code)
        if entry is None:
            return {"status": "not_found", "code": code, "species": species, "entry": None,
                    "free": box.number_free(species, code)}
        return {"status": "deleted" if entry["deleted"] else "match", "code": code, "species": species, "entry": entry}
    if not species or not iv:
        return None
    kind = [e for e in entries if e.get("species") == species] if entries is not None else box.list(species)
    if len(kind) != 1 or kind[0].get("iv") != iv:
        return None
    return {"status": "sole", "code": kind[0].get("code"), "species": species, "entry": kind[0]}


def plan(scan_id: str, individuals: list[dict], box, data) -> tuple[list[dict], dict[int, dict]]:
    """For every candidate: saved already, ready to save (new or which entry to update), or held
    for a check with the reasons. Also returns the normalized values to save, by candidate index."""
    duplicates = accuracy.duplicate_candidates(individuals)
    entries = None
    items, normalized = [], {}
    for index, individual in enumerate(individuals):
        approval = box.approval(scan_id, index)
        if approval is not None:
            items.append({"index": index, "status": "saved", "approval": approval})
            continue
        reasons = accuracy.gate(individual)
        if index in duplicates:
            reasons.append("같은 스캔에 같은 종·IV·HP 후보가 또 있음 (한 마리가 둘로 나뉘었을 수 있음)")
        values, target = None, None
        try:
            values = review.normalize(raw_values(individual), data)
        except ValueError as error:
            reasons.append(str(error))
        if entries is None:
            entries = box.list()
        match = match_target(individual, box, values, entries)
        status = match["status"] if match else None
        code, species = (match["code"], match["species"]) if match else (None, None)
        if status == "not_found" and match["free"]:
            # A box started over: saved as new, keeping the number in the nickname. The same
            # species and IV already saved under another number still needs a look.
            same = [e for e in entries if e.get("species") == species and values and e.get("iv") == values.get("iv")]
            if same:
                codes = ", ".join(e.get("code") or "-" for e in same)
                reasons.append(f"별명 번호 {code}는 박스에 없지만 같은 종·IV 개체가 있음({codes}번): 갱신인지 확인")
        elif status == "not_found":
            reasons.append(f"별명의 관리 번호 {code}는 박스에서 이미 쓴 적 있는 {species} 번호")
        elif status == "deleted":
            reasons.append(f"별명의 관리 번호 {code}의 {species}는 박스에서 제거됨")
        elif status in ("match", "sole"):
            # sole: the species' only entry, usually without a number (spec 6.3): update it.
            target = match["entry"]
            if values:
                reasons += review.warnings(target, values)
        elif not (individual.get("code") or {}).get("value") and values and values.get("species") and values.get("iv"):
            same = [e for e in entries if e.get("species") == values["species"] and e.get("iv") == values["iv"]]
            if same:
                codes = ", ".join(e.get("code") or "-" for e in same)
                reasons.append(f"박스에 같은 종·IV 개체가 있음({codes}번): 갱신인지 새 개체인지 확인")
        if target is None and values and data is not None:
            # Saved before as the pre-evolution: never saved as new on its own, the user confirms.
            if entries is None:
                entries = box.list()
            evolved = evolution.find(individual, values.get("iv"), box, data, entries)
            if evolved:
                target = box.get(evolved["pokemon_id"])
                which = f"{evolved['species']} {evolved['code']}번" if evolved["code"] else evolved["species"]
                reasons.append(f"진화 의심: 박스의 {which}이(가) {values.get('species')}(으)로 진화한 것 같음, 확인 후 갱신")
        item = {"index": index, "status": "check" if reasons else "ready", "reasons": reasons,
                "action": "update" if target else "new"}
        if target:
            item["target"] = {"id": target["id"], "code": target.get("code"), "species": target.get("species"),
                              "revision": target["revision"]}
        items.append(item)
        if values:
            normalized[index] = values
    return items, normalized


def source(job: dict, result: dict, index: int, kind: str | None = None) -> dict:
    """What a save records about where the values came from (the same for manual and automatic)."""
    candidate = result["individuals"][index]
    found = {
        "scan_id": job["id"],
        "individual": index,
        "filename": job["filename"],
        "frames": candidate["frames"],
        "recognizer": result.get("recognizer"),
        "analysis_created_at": result.get("created_at"),
        "candidate": {key: (candidate.get(key) or {}).get("value") for key in ("species", "cp", "max_hp")},
    }
    if kind:
        found |= {"kind": kind, "rule": RULE_VERSION}
    return found


def record_resources(box, candidate: dict, values: dict, data, scan_id: str, index: int) -> None:
    """Keep the candy, XL, energy and stardust read on screen with the saved candidate."""
    resources = dict(candidate.get("resources") or {})
    if not resources:
        return
    if resources.get("family") and values.get("species") and data:
        # Saved with a corrected species: the candy belongs to that species' family.
        expected = data.candy_name(values["species"])
        resources["family"] = resources["family"] if resources["family"] == expected else expected
    box.record_resources(resources, {"scan_id": scan_id, "individual": index})


def run(store, box, scan_id: str, data) -> dict:
    """Save every candidate that passes; return what was saved and what is held for a check."""
    from .box import Conflict

    job = store.get(scan_id)
    path = store.root / scan_id / RESULT
    if job is None or job["status"] != "ready" or not path.is_file():
        raise FileNotFoundError("분석을 마친 스캔을 찾을 수 없습니다.")
    result = json.loads(path.read_text(encoding="utf-8"))
    items, values = plan(scan_id, result["individuals"], box, data)
    saved, held = [], []
    for item in items:
        if item["status"] == "check":
            held.append(item)
        if item["status"] != "ready":
            continue
        target = item.get("target")
        try:
            entry = box.approve(scan_id, item["index"], values[item["index"]],
                                source(job, result, item["index"], "auto_save"),
                                target["id"] if target else None, target["revision"] if target else None)
        except Conflict as error:  # changed meanwhile: leave it for a check
            held.append({**item, "status": "check", "reasons": [str(error)]})
            continue
        if not entry.get("duplicate"):
            record_resources(box, result["individuals"][item["index"]], values[item["index"]], data, scan_id,
                             item["index"])
        saved.append({**item, "status": "saved", "entry": {"id": entry["id"], "code": entry.get("code"),
                                                           "species": entry.get("species")}})
    return {"rule": RULE_VERSION, "saved": saved, "check": held}


def after_analysis(store, scan_id: str) -> None:
    """Called when a scan's analysis is done: save automatically when the user turned it on for the
    profile the scan belongs to, into that profile's box."""
    from . import profiles

    profile = profiles.of_job(store.get(scan_id))
    if profile != profiles.DEFAULT and profiles.get(store.root, profile) is None:  # removed meanwhile
        return
    root = profiles.folder(store.root, profile)
    if not enabled(root):
        return
    try:
        from ..gamedata import reference
        from .box import BoxStore

        data = reference.load(store.root)
        if data is None:  # without game data no level can be fixed, so nothing would pass
            return
        run(store, BoxStore(root), scan_id, data)
    except Exception:  # automatic saving never fails the analysis; the candidates stay for review
        traceback.print_exc(file=sys.stderr)
