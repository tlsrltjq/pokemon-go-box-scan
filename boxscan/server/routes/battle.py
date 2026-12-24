"""레이드 추천 and 맥스배틀 추천 for a boss the user types, and the type rankings."""
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from ...battle import boss_recommend, max_battle, raid, rankings
from ...gamedata.forms import display_name
from ...gamedata.species import TEMP_NAMES
from .context import Context, json_body
from ..routing import Routes


def router(ctx: Context) -> Routes:
    routes = Routes()
    # The shared names, read as they were when these routes were inside api.create_app.
    box_of = ctx.box_of
    load_reference = ctx.load_reference
    ranking_inputs = ctx.ranking_inputs
    calculating_while = ctx.calculating_while

    @routes.get("/api/rankings")
    def rankings_current():
        """Type rankings (raid attackers, Max attackers, Max tanks), each line with this profile's box.
        Dynamax species are those of the release list and the current Max list (G-Max moves before the
        first refresh)."""
        data = load_reference()
        known, out, saved, available, forms = ranking_inputs(data)
        lists = rankings.with_box(rankings.compute(data, known, out["mega"] if out else None, available),
                                  box_of().list(), data)
        source = None
        if saved:
            manifest = saved["manifest"]
            source = {"credit": manifest["credit"], "fetched_at": manifest["fetched_at"],
                      "counts": {kind: len(rows) for kind, rows in out.items()}}
        forms_source = None
        if forms:
            manifest = forms["manifest"]
            forms_source = {"credit": manifest["credit"], "fetched_at": manifest["fetched_at"],
                            "released": manifest["counts"]["released"]}
        # Plain JSON, sent as it is (2026-12-09: FastAPI's encoder walk over the ~4,300 lines took about a second)
        return JSONResponse({"kinds": rankings.KINDS, "limit": rankings.LIMIT, "show": rankings.SHOW,
                             "level": rankings.LEVEL,
                             "releases": source, "availability": forms_source,
                             "types": [{"code": t, "name": raid.TYPE_NAMES.get(t, t)} for t in rankings.TYPES],
                             "lists": lists})

    @routes.get("/api/raid/options")
    def raid_options(species: str | None = None):
        data = load_reference()
        options = {
            "species": sorted(name for name, pokemon_id in data.korean_names.items() if pokemon_id in data.stats),
            "tiers": [{"id": key, **{k: v for k, v in rule.items() if k != "cpm"}}
                      for key, rule in raid.RULESET["tiers"].items()],
            "weather": [{"id": key, "name": name} for key, name in raid.WEATHER_NAMES.items()],
            "ruleset": raid.RULESET["version"],
        }
        if species:
            forms = data.forms(species)
            if not forms:
                raise HTTPException(404, "기준 데이터에서 그 종을 찾지 못했습니다.")
            pokemon_id = forms[0].pokemon_id
            learnset = (data.learnsets or {}).get(f"{pokemon_id}|Normal") or {}
            options["boss"] = {
                "forms": [{"id": name, "name": display_name(pokemon_id, name) or "기본 모습"}
                          for name in data.form_names(species)],
                "temp": [{"id": k, "name": TEMP_NAMES.get(k, k)} for k in (data.temp_stats or {}).get(pokemon_id, {})],
                "fast": [{"id": m, "name": data.move_names.get(m, m)} for m in learnset.get("fast", [])],
                "charged": [{"id": m, "name": data.move_names.get(m, m)} for m in learnset.get("charged", [])],
            }
        return options

    @routes.post("/api/raid/recommend")
    async def raid_recommend(request: Request):
        payload = await json_body(request)
        data = load_reference()

        def text(key):
            value = payload.get(key)
            return value.strip() or None if isinstance(value, str) else None

        def number(key):
            value = payload.get(key)
            if value in (None, ""):
                return None
            try:
                return float(value)
            except (TypeError, ValueError):
                raise HTTPException(422, "숫자 입력을 확인하세요.") from None

        species = text("species")
        if not species:
            raise HTTPException(422, "보스 이름을 입력하세요.")
        trainers = payload.get("trainers", 1)
        if isinstance(trainers, str) and trainers.strip().isdigit():
            trainers = int(trainers)
        shadow = payload.get("shadow")
        if shadow is not None and not isinstance(shadow, dict):
            raise HTTPException(422, "그림자 레이드 설정이 올바르지 않습니다.")
        dodge = payload.get("dodge") or "auto"
        if dodge not in raid.DODGE_MODES:
            raise HTTPException(422, "회피 방식을 다시 선택하세요.")
        try:
            mega = boss_recommend.mega_mode(payload)
        except raid.RaidError as error:
            raise HTTPException(422, str(error)) from None
        style = text("style") or "party"
        if style not in raid.PARTY_STYLES:
            raise HTTPException(422, "파티 방식을 다시 선택하세요.")
        extra = {"trainers": trainers, "shadow": shadow, "dodge": dodge, "mega": mega, "style": style}
        common = dict(form=text("form"), temp=text("temp"), time_limit_s=number("time_limit_s"),
                      rejoin_delay_s=number("rejoin_delay_s"), boss_fast=text("boss_fast"),
                      boss_charged=text("boss_charged"), **extra)
        entries = box_of().list()
        tier = text("tier") or "5"

        def calculate():  # in a calculation process (boss_recommend.compute), waited for off the event loop
            found = boss_recommend.compute(raid.recommend, data, entries, species, tier,
                                           weather=text("weather") or "", **common)
            if payload.get("compare_weather") is True:
                found["weather_comparison"] = boss_recommend.compute(raid.compare_weather, data, entries, species,
                                                                     tier, **common)
            return found

        try:
            result = await calculating_while(calculate)
        except raid.RaidError as error:
            raise HTTPException(422, str(error)) from None
        result["boss"]["temp_name"] = TEMP_NAMES.get(result["boss"]["temp"])
        return result

    @routes.get("/api/max/options")
    def max_options(species: str | None = None):
        data = load_reference()
        options = {
            "species": sorted(name for name, pokemon_id in data.korean_names.items() if pokemon_id in data.stats),
            "tiers": [{"id": key, "name": rule["name"], "hp": rule["hp"], "time_limit": rule["time_limit"]}
                      for key, rule in max_battle.RULESET["tiers"].items()],
            "weather": [{"id": key, "name": name} for key, name in raid.WEATHER_NAMES.items()],
            "ruleset": max_battle.RULESET["version"],
        }
        if species:
            forms = data.forms(species)
            if not forms:
                raise HTTPException(404, "기준 데이터에서 그 종을 찾지 못했습니다.")
            pokemon_id = forms[0].pokemon_id
            learnset = (data.learnsets or {}).get(f"{pokemon_id}|Normal") or {}
            options["boss"] = {
                "forms": [{"id": name, "name": display_name(pokemon_id, name) or "기본 모습"}
                          for name in data.form_names(species)],
                "charged": [{"id": m, "name": data.move_names.get(m, m),
                             "type": raid.TYPE_NAMES.get(getattr(raid.find_move(data, m), "type", None))}
                            for m in learnset.get("charged", [])],
            }
        return options

    @routes.post("/api/max/recommend")
    async def max_recommend(request: Request):
        payload = await json_body(request)
        data = load_reference()

        def text(key):
            value = payload.get(key)
            return value.strip() or None if isinstance(value, str) else None

        def number(key):
            value = payload.get(key)
            if value in (None, ""):
                return None
            try:
                return float(value)
            except (TypeError, ValueError):
                raise HTTPException(422, "숫자 입력을 확인하세요.") from None

        species = text("species")
        if not species:
            raise HTTPException(422, "보스 이름을 입력하세요.")
        trainers = number("trainers") or 1
        if trainers != int(trainers):
            raise HTTPException(422, "함께하는 트레이너 수는 1~4명입니다.")
        dodge = payload.get("dodge") or "auto"
        if dodge not in raid.DODGE_MODES:
            raise HTTPException(422, "회피 방식을 다시 선택하세요.")
        entries = box_of().list()
        try:
            return await calculating_while(lambda: boss_recommend.compute(
                max_battle.recommend, data, entries, species, text("tier") or "1", form=text("form"),
                weather=text("weather") or "", time_limit_s=number("time_limit_s"),
                boss_charged=text("boss_charged"), orbs=payload.get("orbs") is not False, trainers=int(trainers),
                dodge=dodge))
        except raid.RaidError as error:
            raise HTTPException(422, str(error)) from None

    return routes
