"""Shared by the sync scripts: edit mapping files in place and record what was added."""

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIDEOGAMES = ROOT / "videogames"
PROVIDER_LIBS = ROOT / "provider_libs"
SECTIONS = ("characters", "stages")
FALLBACK_KEYS = ("", "None")  # "Unknown" entries, which stay at the end of a section
ATTEMPTS = 4


def fetch(url, data=None, headers=None):
    """Return the response body, retrying when rate limited or on network and server errors."""
    request = urllib.request.Request(
        url, data=data, headers={"User-Agent": "mapping-sync", **(headers or {})}
    )
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            retryable = error.code == 429 or error.code >= 500
            if not retryable or attempt == ATTEMPTS:
                detail = error.read().decode(errors="replace")[:300]
                raise RuntimeError(f"{url} returned HTTP {error.code}: {detail}") from error
        except OSError:
            if attempt == ATTEMPTS:
                raise
        time.sleep(15 * attempt)


def insert(existing, added):
    """Add entries to a section, before any fallbacks at its end."""
    keys = list(existing)
    end = len(keys)
    while end and keys[end - 1] in FALLBACK_KEYS:
        end -= 1
    merged = {key: existing[key] for key in keys[:end]}
    merged.update(added)
    merged.update({key: existing[key] for key in keys[end:]})
    return merged


def replace_section(text, section, entries):
    """Rewrite one section, leaving the formatting of the rest of the file alone."""
    match = re.search(rf'^([ \t]*)"{section}"\s*:\s*', text, re.MULTILINE)
    indent = match[1] if match else "  "
    rendered = json.dumps(entries, ensure_ascii=False, indent=indent).replace("\n", "\n" + indent)
    if match:
        _, end = json.JSONDecoder().raw_decode(text, match.end())
        return text[: match.end()] + rendered + text[end:]
    body, tail = re.fullmatch(r"(.*\S)(\s*\}\s*)", text, re.DOTALL).groups()
    return f'{body},\n{indent}"{section}": {rendered}{tail}'


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_sections(path, sections):
    """Write the given sections to a mapping file, checking that nothing else changed."""
    raw = path.read_bytes().decode("utf-8")
    text = raw.replace("\r\n", "\n")
    expected = {**json.loads(text), **sections}
    for section, entries in sections.items():
        text = replace_section(text, section, entries)
    if json.loads(text) != expected:
        raise RuntimeError("rewritten file does not match the expected data")
    if "\r\n" in raw:
        text = text.replace("\n", "\r\n")
    path.write_bytes(text.encode("utf-8"))


def run(paths, sync_file, title):
    """Sync every file, write the commit message, and return the exit code."""
    changes, failed = {}, False
    for path in sorted(paths):
        try:
            lines = sync_file(path)
        except Exception as error:  # one broken file must not block the others
            failed = True
            print(f"::error::{path.name}: {error}")
            continue
        print(f"{path.name}: {len(lines)} change(s)")
        for line in lines:
            print(f"  {line}")
        if lines:
            changes[path.stem] = lines

    message_file = os.environ.get("COMMIT_MESSAGE_FILE")
    if changes and message_file:
        body = "\n\n".join("\n".join([f"{name}:", *lines]) for name, lines in changes.items())
        message = f"{title} for {', '.join(changes)}\n\n{body}\n"
        Path(message_file).write_text(message, encoding="utf-8")
    return 1 if failed else 0
