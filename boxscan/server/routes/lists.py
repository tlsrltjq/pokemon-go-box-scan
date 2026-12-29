"""How the lists from outside stand (battle/sources.py): the pages that show one ask this from time to time, tell the
user how old it is and why the last look failed, and show a new one by themselves (web/lists.js)."""
from ...battle import sources
from .context import Context
from ..routing import Routes


def router(ctx: Context) -> Routes:
    routes = Routes()

    @routes.get("/api/lists")
    def lists_now(back: bool = False):
        """Never waits for a download. Somebody is looking, so a list that is due is looked at now; with `back` they
        have just come back to the page, and one that failed for want of a connection is tried again."""
        running = ctx.refresher.look(back)
        return {"auto": ctx.refresher.on, "running": running, "lists": sources.status(ctx.store.root)}

    return routes
