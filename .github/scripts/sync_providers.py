"""Add characters and stages that SmartCV apps can report to provider_libs/smartcv-*.json.

For each of those files, the GitHub repository in "download" is expected to have a
<defaultVideogame>.py with `characters` and (optionally) `stages` lists. New apps that follow
this need no change here.

Names are matched to start.gg ids through videogames/<defaultVideogame>.json. A name without a
match is added as null, and filled in by a later run once start.gg has it. Ids that are already
set are never changed, so a wrong or missing match can be corrected by hand.
"""

import ast
import re
import sys
import unicodedata

from mappings import (
    FALLBACK_KEYS, PROVIDER_LIBS, SECTIONS, VIDEOGAMES, fetch, insert, load, run, write_sections,
)

REPOSITORY = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?/?")


def words(name):
    """Lowercase words without accents or punctuation, e.g. "Jack-O'" -> ("jack", "o")."""
    plain = unicodedata.normalize("NFKD", name)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return tuple(re.findall(r"[^\W_]+", re.sub(r"['’]", "", plain.lower())))


def find_id(name, startgg, section, used):
    """The start.gg id for a name, or None unless there is exactly one candidate."""
    target = words(name)
    if not target:
        return None
    candidates = {int(id_): words(other) for id_, other in startgg.items() if id_.isdigit()}
    exact = [id_ for id_, other in candidates.items() if "".join(other) == "".join(target)]
    if exact or section != "characters":
        return exact[0] if len(exact) == 1 else None
    # start.gg often has short names, like "Lucy" for "Lucy Kushinada". Stages don't get this:
    # "Pokemon Stadium" and "Pokemon Stadium 2" are different stages.
    partial = [
        id_ for id_, other in candidates.items()
        if other and id_ not in used
        and (target[: len(other)] == other or other[: len(target)] == target)
    ]
    return partial[0] if len(partial) == 1 else None


def read_lists(source):
    """Read the name lists out of an app's source, without running it."""
    lists = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in SECTIONS:
                lists[node.targets[0].id] = ast.literal_eval(node.value)
    if not lists.get("characters"):
        raise RuntimeError("the app has no characters list")
    return lists


def sync_section(section, existing, names, startgg):
    """Return the entries that are new, and those that were null and now have an id."""
    entries = {name: id_ for name, id_ in existing.items() if name not in FALLBACK_KEYS}
    for name in names:
        if name not in FALLBACK_KEYS:
            entries.setdefault(name, None)
    used = {id_ for id_ in entries.values() if id_ is not None}
    # Exact matches claim their id first, so that a partial match can't take it.
    for allow_partial in (False, True):
        for name, id_ in entries.items():
            if id_ is None:
                found = find_id(name, startgg, section if allow_partial else None, used)
                if found is not None:
                    entries[name] = found
                    used.add(found)
    added = {name: id_ for name, id_ in entries.items() if name not in existing}
    filled = {
        name: id_ for name, id_ in entries.items() if name in existing and existing[name] != id_
    }
    return added, filled


def sync_file(path):
    data = load(path)
    game = data["defaultVideogame"]
    repository = REPOSITORY.fullmatch(data["download"])
    if not repository:
        raise RuntimeError(f"download is not a GitHub repository: {data['download']}")
    lists = read_lists(fetch(f"https://raw.githubusercontent.com/{repository[1]}/HEAD/{game}.py"))
    videogame = load(VIDEOGAMES / f"{game}.json")

    changed, lines = {}, []
    for section, names in lists.items():
        existing = data.get(section) or {}
        added, filled = sync_section(section, existing, names, videogame.get(section) or {})
        if added or filled:
            changed[section] = insert({**existing, **filled}, added)
            lines += [f"{section}: {name} ({id_ or 'no id yet'})" for name, id_ in added.items()]
            lines += [f"{section}: {name} now has an id ({id_})" for name, id_ in filled.items()]
        final = changed.get(section, existing)
        missing = [n for n, id_ in final.items() if id_ is None and n not in FALLBACK_KEYS]
        # Only worth a warning if start.gg has ids for this section at all.
        if missing and any(id_.isdigit() for id_ in videogame.get(section) or {}):
            print(f"::warning::{path.name} {section} without a start.gg id: {', '.join(missing)}")
    if changed:
        write_sections(path, changed)
    return lines


if __name__ == "__main__":
    sys.exit(run(PROVIDER_LIBS.glob("smartcv-*.json"), sync_file, "Update SmartCV mappings"))
