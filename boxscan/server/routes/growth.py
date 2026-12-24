"""육성 목표: the stored list of what to grow and how far the box has got (box/growth.py)."""
from starlette.exceptions import HTTPException
from starlette.requests import Request

from ...box import growth
from ...gamedata import reference
from .context import Context, json_body
from ..routing import Routes


def router(ctx: Context) -> Routes:
    routes = Routes()

    def checked() -> dict:
        box = ctx.box_of()
        return {"plan": growth.check(box.growth_plan(), box.list(), reference.load_or_none(ctx.store.root))}

    @routes.get("/api/growth")
    def growth_plan():
        return checked()

    @routes.put("/api/growth")
    async def growth_replace(request: Request):
        payload = await json_body(request)
        box = ctx.box_of()
        try:
            plan = growth.normalize(payload, box.list(), reference.load_or_none(ctx.store.root))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        box.set_growth_plan(plan)
        return checked()

    @routes.delete("/api/growth")
    def growth_clear():
        ctx.box_of().set_growth_plan(None)
        return checked()

    @routes.delete("/api/growth/goals/{goal_id}")
    def growth_remove(goal_id: str):
        box = ctx.box_of()
        plan = box.growth_plan()
        try:
            plan = growth.without(plan or {}, goal_id)
        except KeyError:
            raise HTTPException(404, "목표를 찾지 못했습니다.") from None
        box.set_growth_plan(plan if plan["goals"] else None)
        return checked()

    return routes
