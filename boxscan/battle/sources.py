"""Refreshing the saved outside lists in one go: the raid and Max Battle bosses, the event calendar, the
released Dynamax, Gigantamax and Mega forms, and the released species, forms and Shadow forms. Only when
the user asks (the 갱신 button, `raids update`); nothing of the box is sent. The field research list joined
on 2026-12-15. Before 2026-12-09 the order
and the keep-the-previous-copy rule were written twice, in the web server and the command line."""
from pathlib import Path

from ..gamedata import availability, events, releases, research
from . import bosses

# After the boss list, in this order; each failure keeps that source's previous copy.
LATER = (("events", events.update), ("releases", releases.update), ("availability", availability.update),
         ("research", research.update))


def refresh(data_dir: Path, fetch=None) -> dict:
    """Downloads every source. The boss list comes first: when it fails nothing is changed and its error
    is raised (OSError or ValueError). A later source that fails keeps its previous copy; its error is in
    "errors" under its name and its result is None."""
    found = {"bosses": bosses.update(data_dir, fetch=fetch), "errors": {}}
    for name, update in LATER:
        try:
            found[name] = update(data_dir, fetch=fetch)
        except (OSError, ValueError) as error:
            found[name] = None
            found["errors"][name] = str(error)
    return found
