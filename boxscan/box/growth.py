"""육성 목표: a ranked list of what to grow, kept with the box and checked against the saved entries.

The list is made outside the app: by the user's own AI assistant from the AI export, or with Claude following
docs/growth-analysis.md. This list is not calculated here (what the app itself suggests is growth_list.py, a list of
its own) and the app calls no AI (CLAUDE.md); it only keeps the list and tells which goals the box has reached. A goal
names box entries and what each should become (species, level, moves). Once every entry is there, the goal is done: a
rescan or an edit that reaches it takes it off the open list without anyone ticking it. Nothing here changes an entry.
"""
import uuid

LIMITS = {"goals": 50, "steps": 6, "title": 80, "text": 200}
PLAN_KEYS = ("title", "basis", "made_at", "made_by")


def _text(value, what: str, limit: int, required: bool = False) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValueError(f"{what}을(를) 적어 주세요.")
        return None
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError(f"{what}은(는) {limit}자 이하의 글자로 적어 주세요.")
    return value.strip()


def _level(value, where: str) -> float | None:
    if value is None or value == "":
        return None
    try:
        level = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{where}: 레벨은 숫자로 적어 주세요.") from None
    if not 1 <= level <= 51 or level * 2 != int(level * 2):
        raise ValueError(f"{where}: 레벨은 1~51 사이, 0.5 단위로 적어 주세요.")
    return level


def _move(value, fast: bool, data, where: str) -> str:
    """A move id from an id or a Korean name; the slot decides between a fast and a charged move."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: 기술을 확인하세요.")
    value = value.strip()
    names = (data.move_names or {}) if data is not None else {}
    stats = (data.move_stats or {}) if data is not None else {}
    if value in names or value in stats:
        if value.endswith("_FAST") != fast:
            raise ValueError(f"{where}: {value}은(는) {'노말' if fast else '스페셜'} 기술이 아닙니다.")
        return value
    if data is None:
        raise ValueError("게임 데이터가 없어 기술 이름을 확인할 수 없습니다. 기술 ID로 적어 주세요.")
    found = sorted(move_id for move_id, name in names.items()
                   if name == value and move_id.endswith("_FAST") == fast)
    found = [move_id for move_id in found if move_id in stats] or found
    if not found:
        raise ValueError(f"{where}: {'노말' if fast else '스페셜'} 기술 '{value}'을(를) 찾지 못했습니다.")
    return found[0]


def _label(entry: dict) -> str:
    level = (entry.get("level") or {}).get("value")
    iv = entry.get("iv") or {}
    parts = [f"Lv{level:g}" if level is not None else None,
             "/".join(str(iv.get(key)) for key in ("attack", "defense", "stamina")) if iv else None]
    name = ("그림자 " if entry.get("shadow") is True else "") + (entry.get("species") or "종 미확인") \
        + (f" {entry['code']}" if entry.get("code") else "")
    details = ", ".join(part for part in parts if part)
    return f"{name} ({details})" if details else name


def _entry_of(step: dict, entries: list[dict], where: str) -> dict:
    by_id = {entry["id"]: entry for entry in entries}
    if step.get("pokemon_id"):
        entry = by_id.get(str(step["pokemon_id"]))
        if entry is None:
            raise ValueError(f"{where}: 박스에서 개체({step['pokemon_id']})를 찾지 못했습니다.")
        return entry
    species = _text(step.get("from_species"), "종", 20)
    if species is None:
        raise ValueError(f"{where}: 개체를 pokemon_id나 종(from_species)과 관리 번호(code)로 적어 주세요.")
    found = [entry for entry in entries if entry.get("species") == species]
    named = species
    code = str(step.get("code") or "").strip()
    if code:  # "3", "03" and "003" name number 3
        code = f"{int(code):02d}" if code.isdigit() else code
        found, named = [entry for entry in found if entry.get("code") == code], f"{species} {code}"
    iv = str(step.get("iv") or "").strip()
    if iv:  # entries before evolving have no number: "15/11/14" picks one
        found = [entry for entry in found if "/".join(str((entry.get("iv") or {}).get(key))
                                                     for key in ("attack", "defense", "stamina")) == iv]
        named += f" ({iv})"
    if not found:
        raise ValueError(f"{where}: 박스에서 {named}을(를) 찾지 못했습니다.")
    if len(found) > 1:
        raise ValueError(f"{where}: {named}이(가) {len(found)}마리입니다. 관리 번호(code)나 IV(iv)로 하나를 골라 주세요.")
    return found[0]


def normalize(plan, entries: list[dict], data) -> dict:
    """The plan as it is stored: every goal with an id and every step tied to a box entry by its id, with moves
    as move ids. A ValueError says what to fix (in Korean, for the page)."""
    if not isinstance(plan, dict) or not isinstance(plan.get("goals"), list):
        raise ValueError("목표 목록(goals)이 있는 JSON이어야 합니다.")
    goals = plan["goals"]
    if not goals or len(goals) > LIMITS["goals"]:
        raise ValueError(f"목표는 1~{LIMITS['goals']}개로 적어 주세요.")
    live = [entry for entry in entries if not entry.get("deleted")]
    out = {key: _text(plan.get(key), key, LIMITS["text"]) for key in PLAN_KEYS}
    out["goals"] = []
    seen = set()
    for number, goal in enumerate(goals, 1):
        where = f"{number}번 목표"
        if not isinstance(goal, dict):
            raise ValueError(f"{where}: 형식이 올바르지 않습니다.")
        steps = goal.get("steps")
        if not isinstance(steps, list) or not steps or len(steps) > LIMITS["steps"]:
            raise ValueError(f"{where}: 개체(steps)를 1~{LIMITS['steps']}개 적어 주세요.")
        goal_id = goal.get("id") if isinstance(goal.get("id"), str) and 0 < len(goal["id"]) <= 40 else None
        goal_id = goal_id if goal_id and goal_id not in seen else uuid.uuid4().hex[:12]
        seen.add(goal_id)
        clean = {"id": goal_id, "title": _text(goal.get("title"), f"{where}의 제목", LIMITS["title"], True)}
        for key, what in (("effect", "효과"), ("cost", "비용"), ("note", "메모")):
            clean[key] = _text(goal.get(key), f"{where}의 {what}", LIMITS["text"])
        clean["steps"] = []
        for index, step in enumerate(steps, 1):
            at = f"{where} {index}번째 개체" if len(steps) > 1 else where
            if not isinstance(step, dict):
                raise ValueError(f"{at}: 형식이 올바르지 않습니다.")
            entry = _entry_of(step, live, at)
            target = {"pokemon_id": entry["id"], "label": _label(entry),
                      "species": _text(step.get("species"), f"{at}의 목표 종", 20),
                      "level": _level(step.get("level"), at),
                      "fast": _move(step["fast"], True, data, at) if step.get("fast") else None,
                      "charged": []}
            charged = step.get("charged") or []
            if isinstance(charged, str):
                charged = [charged]
            if not isinstance(charged, list) or len(charged) > 2:
                raise ValueError(f"{at}: 스페셜 기술은 2개까지 적어 주세요.")
            target["charged"] = [_move(move, False, data, at) for move in charged]
            if target["species"] and data is not None and target["species"] not in (data.korean_names or {}):
                raise ValueError(f"{at}: 목표 종 '{target['species']}'을(를) 게임 데이터에서 찾지 못했습니다.")
            if not (target["species"] or target["level"] or target["fast"] or target["charged"]):
                raise ValueError(f"{at}: 목표(종, 레벨, 기술) 중 하나는 적어 주세요.")
            clean["steps"].append(target)
        out["goals"].append(clean)
    return out


def _current(step: dict, by_id: dict[str, dict], entries: list[dict], since: str | None) -> dict | None:
    """The entry a step is about now: the same entry, or, when the evolved Pokémon was saved again as a new
    entry after the plan was set, the only such new entry of the target species with the same IV and shadow
    (as evolution.find does). An older entry with the same IV is another Pokémon (2026-12-14: a 맘모꾸리
    already in the box had the IV of the 꾸꾸리 to evolve)."""
    entry = by_id.get(step["pokemon_id"])
    if entry is not None and (not step.get("species") or entry.get("species") == step["species"]):
        return entry
    if step.get("species") and entry is not None and entry.get("iv") and since:
        found = [other for other in entries if other.get("species") == step["species"]
                 and other.get("iv") == entry["iv"] and other.get("shadow") == entry.get("shadow")
                 and other["id"] != entry["id"] and (other.get("created_at") or "") > since]
        if len(found) == 1:
            return found[0]
    return entry


def _move_ids(entry: dict) -> tuple[str | None, list[str]]:
    moves = entry.get("moves") or {}
    fast = (moves.get("fast") or {}).get("move_id")
    return fast, [move.get("move_id") for move in moves.get("charged") or [] if move]


def check(plan: dict | None, entries: list[dict], data) -> dict | None:
    """The stored plan with each goal's progress: per step the conditions (목표, 지금, 맞음), and the goal's
    state: "done" when every condition is met, "missing" when an entry is no longer in the box, else "open"."""
    if plan is None:
        return None
    live = [entry for entry in entries if not entry.get("deleted")]
    by_id = {entry["id"]: entry for entry in live}
    names = (data.move_names or {}) if data is not None else {}
    move_name = lambda move_id: names.get(move_id, move_id) if move_id else None
    goals = []
    for goal in plan.get("goals") or []:
        steps, state, reached = [], "done", []
        for step in goal["steps"]:
            entry = _current(step, by_id, live, plan.get("updated_at"))
            conditions = []
            if entry is None:
                state = "missing"
                steps.append({**step, "now": None, "conditions": [], "fast_name": move_name(step.get("fast")),
                              "charged_names": [move_name(move) for move in step.get("charged") or []]})
                continue
            if step.get("species"):
                conditions.append({"what": "종", "want": step["species"], "now": entry.get("species"),
                                   "ok": entry.get("species") == step["species"]})
            if step.get("level") is not None:
                level = (entry.get("level") or {}).get("value")
                conditions.append({"what": "레벨", "want": f"{step['level']:g}",
                                   "now": f"{level:g}" if level is not None else "모름",
                                   "ok": level is not None and level >= step["level"]})
            fast, charged = _move_ids(entry)
            if step.get("fast"):
                conditions.append({"what": "노말 기술", "want": move_name(step["fast"]), "now": move_name(fast) or "모름",
                                   "ok": fast == step["fast"]})
            for move in step.get("charged") or []:
                conditions.append({"what": "스페셜 기술", "want": move_name(move),
                                   "now": ", ".join(filter(None, map(move_name, charged))) or "모름",
                                   "ok": move in charged})
            if not all(condition["ok"] for condition in conditions) and state == "done":
                state = "open"
            reached.append(entry.get("updated_at"))
            steps.append({**step, "now": {"pokemon_id": entry["id"], "label": _label(entry)},
                          "conditions": conditions, "fast_name": move_name(step.get("fast")),
                          "charged_names": [move_name(move) for move in step.get("charged") or []]})
        goals.append({**goal, "steps": steps, "state": state,
                      "done_at": max(filter(None, reached), default=None) if state == "done" else None})
    return {**plan, "goals": goals}


def without(plan: dict, goal_id: str) -> dict:
    """The plan with one goal taken off (the user removed it); KeyError when it is not there."""
    goals = [goal for goal in plan.get("goals") or [] if goal["id"] != goal_id]
    if len(goals) == len(plan.get("goals") or []):
        raise KeyError(goal_id)
    return {**plan, "goals": goals}
