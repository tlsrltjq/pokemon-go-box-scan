"""What the 내 박스 page shows with each saved entry beyond its stored values: the candy family, the mega
forms with their CP, types and moves at the entry's level and IV, its types and the forms the user can pick.
Worked out from the game data on every list; nothing here is stored. Moved out of the web server on
2026-12-09 (api._with_family)."""
from ..gamedata.forms import display_name
from . import raid
from ..gamedata import species as species_names
from ..gamedata.reference import Reference


def with_details(entries: list[dict], data: Reference | None) -> list[dict]:
    """Adds candy_family, mega, types and form_options to each entry (in place) and returns the list.
    The candy name and form choices depend on the species only, so they are looked up once per species
    (2026-12-09: per entry they were most of this function's time for a box of 13,500)."""
    families, choices = {}, {}
    for entry in entries:
        species = entry.get("species")
        if species not in families:
            families[species] = data.candy_name(species) if data else None
            choices[species] = form_options(data, species)
        entry["candy_family"] = families[species]
        entry["mega"] = species_names.mega_info(data, entry)
        if entry["mega"] is not None:  # CP, types and moves once mega evolved, at this level and IV
            entry["mega"]["forms"] = [{**form, "evolved": form["kind"] in entry["mega"]["evolved_kinds"]}
                                      for form in raid.mega_preview(data, entry)]
        entry["types"] = raid.types_of(data, entry["dex"], entry.get("form")) if data and entry.get("dex") else []
        entry["form_options"] = [dict(option) for option in choices[species]]
    return entries


def form_options(data: Reference | None, species: str | None) -> list[dict]:
    """Forms the user can pick for a species with more than one (히스이의 모습, 영물폼)."""
    forms = data.forms(species) if data and species else []
    if not forms:
        return []
    pokemon_id = forms[0].pokemon_id
    names = data.form_names(species) + [c["target"] for c in (data.form_changes or {}).get(pokemon_id, [])]
    options = [{"id": name, "name": display_name(pokemon_id, name) or "기본 모습"} for name in dict.fromkeys(names)]
    return options if len(options) > 1 else []
