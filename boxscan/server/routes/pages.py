"""The pages (HTML, each with its own script under /assets) and the health check."""
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, RedirectResponse

from .context import Context


WEB = Path(__file__).parents[1] / "web"


def router(ctx: Context) -> APIRouter:
    routes = APIRouter()

    @routes.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @routes.get("/box")
    def box_page():
        return FileResponse(WEB / "box.html")

    @routes.get("/raid")
    def raid_page():
        return FileResponse(WEB / "raid.html")

    @routes.get("/max")
    def max_page():
        return FileResponse(WEB / "max.html")

    @routes.get("/events")
    def events_page():
        return FileResponse(WEB / "events.html")

    @routes.get("/rankings")
    def rankings_page():
        return FileResponse(WEB / "rankings.html")

    @routes.get("/research")
    def research_page():
        return FileResponse(WEB / "research.html")

    @routes.get("/growth")
    def growth_page():
        return FileResponse(WEB / "growth.html")

    @routes.get("/raids")
    def raids_page():
        # The former 레이드·이벤트 page: its raid part is now on 레이드 추천, its calendar on 이벤트.
        return RedirectResponse("raid", status_code=307)  # relative: stays inside /p/<id>/

    @routes.get("/api/health")
    def health():
        return {"status": "ok"}

    return routes
