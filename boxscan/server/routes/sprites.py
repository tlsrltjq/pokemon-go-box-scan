"""The Pokémon images: served from the local copy, downloaded only when the user presses the button."""
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse

from ...gamedata import events, reference, research, sprites
from .context import Context
from ..routing import Routes


def router(ctx: Context) -> Routes:
    routes = Routes()
    # The shared names, read as they were when these routes were inside api.create_app.
    store = ctx.store
    raid_listing = ctx.raid_listing

    def sprite_targets() -> tuple[list[str], object]:
        """Images for all that the game data knows and for the forms that only the saved raid list, the event calendar
        or the field research names, and the game data (its English species names make the source's file names)."""
        data = reference.load_or_none(store.root)
        bosses = []
        if data is not None and data.move_stats:
            listing = raid_listing(data)
            bosses += [b for b in listing["raids"] + listing["max_battles"] if b["status"] == "ok"]
        try:
            calendar = events.view(events.current(store.root), data)
        except (OSError, ValueError, KeyError):
            calendar = {"events": []}
        bosses += [b for e in calendar["events"] for b in e["bosses"] + ([e["spotlight"]] if e["spotlight"] else [])
                   if b.get("dex")]
        try:
            tasks = research.view(research.current(store.root), data)
        except (OSError, ValueError, KeyError):
            tasks = {"groups": []}
        bosses += [r for g in tasks["groups"] for t in g["tasks"] for r in t["rewards"] if r.get("dex")]
        return sprites.wanted(data, bosses), data

    @routes.get("/api/sprite")
    def sprite(dex: int, form: str | None = None, temp: str | None = None, shiny: bool = False):
        """A stored Pokémon image; 404 until the user downloads the images."""
        path = sprites.find(store.root, dex, sprites.suffix(form, temp), shiny)
        if path is None:
            raise HTTPException(404, "이미지를 아직 받지 않았습니다.")
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "max-age=86400"})

    @routes.get("/api/sprites")
    def sprites_status():
        return sprites.status(store.root, sprite_targets()[0])

    @routes.post("/api/sprites/download")
    def sprites_download():
        # Goes to the internet only when the user presses the button; the box itself is not sent.
        names, data = sprite_targets()
        result = sprites.download(store.root, names, data)
        return {**result, **sprites.status(store.root, names)}

    return routes
