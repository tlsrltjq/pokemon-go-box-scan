"""The profiles (a box per game account; a local name tag, not a login) and the profile's settings."""
from starlette.exceptions import HTTPException
from starlette.requests import Request

from ...box import autosave, profiles
from .context import Context, json_body
from ..routing import Routes


def router(ctx: Context) -> Routes:
    routes = Routes()
    # The shared names, read as they were when these routes were inside api.create_app.
    store = ctx.store
    capture = ctx.capture
    boxes = ctx.boxes
    boxes_lock = ctx.boxes_lock
    profile_id = ctx.profile_id
    profile_root = ctx.profile_root

    @routes.get("/api/profiles")
    def profile_list():
        return {"profiles": profiles.listing(store.root), "current": profile_id(), "colors": list(profiles.COLORS)}

    @routes.post("/api/profiles", status_code=201)
    async def profile_create(request: Request):
        payload = await json_body(request)
        try:
            return profiles.create(store.root, payload.get("name"), payload.get("color"))
        except profiles.ProfileError as error:
            raise HTTPException(422, str(error)) from None

    @routes.patch("/api/profiles/{target}")
    async def profile_update(target: str, request: Request):
        payload = await json_body(request)
        try:
            return profiles.update(store.root, target, payload.get("name"), payload.get("color"))
        except profiles.ProfileError as error:
            raise HTTPException(422, str(error)) from None

    @routes.delete("/api/profiles/{target}")
    def profile_remove(target: str):
        current = capture.status()
        if current and current.get("running") and profiles.of_job(store.get(current["scan_id"])) == target:
            raise HTTPException(409, "이 프로필로 실시간 캡처 중입니다. 먼저 중지하세요.")
        ctx.growth_runs.forget(store.root / profiles.FOLDER / target)
        try:
            moved = profiles.remove(store.root, target)
        except profiles.ProfileError as error:
            raise HTTPException(422, str(error)) from None
        with boxes_lock:
            boxes.pop(target, None)
        return {"removed": target, "kept_at": moved}

    @routes.get("/api/settings")
    def settings_read():
        return {"auto_save": autosave.enabled(profile_root())}

    @routes.put("/api/settings")
    async def settings_write(request: Request):
        payload = await json_body(request)
        value = payload.get("auto_save")
        if not isinstance(value, bool):
            raise HTTPException(422, "자동 저장 설정 값이 올바르지 않습니다.")
        autosave.set_enabled(profile_root(), value)
        return {"auto_save": value}

    return routes
