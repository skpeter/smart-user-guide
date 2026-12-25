"""Add characters and stages that are on start.gg but missing from videogames/*.json.

Every file in videogames/ with a "startggId" is synced, so new games need no change here.
Entries are only ever added: existing names and ids are never renamed or removed.
Needs STARTGG_TOKEN in the environment. Standard library only.
"""

import json
import os
import sys

from mappings import SECTIONS, VIDEOGAMES, fetch, insert, load, run, write_sections

API_URL = "https://api.start.gg/gql/alpha"
QUERY = """
query VideogameEntries($id: ID!) {
  videogame(id: $id) {
    characters { id name }
    stages { id name }
  }
}
"""


def fetch_videogame(startgg_id):
    body = json.loads(
        fetch(
            API_URL,
            data=json.dumps({"query": QUERY, "variables": {"id": startgg_id}}).encode(),
            headers={
                "Authorization": f"Bearer {os.environ['STARTGG_TOKEN']}",
                "Content-Type": "application/json",
            },
        )
    )
    if body.get("errors") or body.get("success") is False:
        raise RuntimeError(f"start.gg error: {body.get('errors') or body.get('message')}")
    videogame = (body.get("data") or {}).get("videogame")
    if not videogame:
        raise RuntimeError(f"start.gg has no videogame with id {startgg_id}")
    return videogame


def sync_file(path):
    data = load(path)
    if not data.get("startggId"):
        print(f"::warning::{path.name} has no startggId, skipped")
        return []

    videogame = fetch_videogame(data["startggId"])
    changed, lines = {}, []
    for section in SECTIONS:
        existing = data.get(section) or {}
        remote = sorted(videogame.get(section) or [], key=lambda entry: int(entry["id"]))
        added = {
            str(entry["id"]): entry["name"]
            for entry in remote
            if entry.get("name") and str(entry["id"]) not in existing
        }
        if added:
            changed[section] = insert(existing, added)
            lines += [f"{section}: {name} ({id_})" for id_, name in added.items()]
    if changed:
        write_sections(path, changed)
    return lines


if __name__ == "__main__":
    if not os.environ.get("STARTGG_TOKEN"):
        sys.exit("STARTGG_TOKEN is not set")
    sys.exit(run(VIDEOGAMES.glob("*.json"), sync_file, "Add new start.gg entries"))
