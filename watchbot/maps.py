"""The VSR map list (vsrmaplist.json), used for map details and /map."""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

VSR_SITE = "https://vsr.bz"


@dataclass(frozen=True)
class VsrMap:
    name: str
    file: str
    image: str | None
    pools: int | None
    loose: int | None
    author: str | None
    description: str
    size: str | None
    base_to_base: int | None

    @property
    def url(self) -> str:
        return f"{VSR_SITE}/map/{self.file}/"


def _clean(text: str | None) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    text = html.unescape(re.sub(r"<[^>]*>", "", text))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


@lru_cache(maxsize=1)
def all_maps() -> tuple[VsrMap, ...]:
    raw = json.loads(resources.files("watchbot.data").joinpath("vsrmaplist.json").read_text(encoding="utf-8"))
    maps = []
    for entry in raw:
        size = entry.get("Size") or {}
        maps.append(VsrMap(
            name=entry.get("Name") or entry.get("File") or "Unknown",
            file=(entry.get("File") or "").lower(),
            image=entry.get("Image") or None,
            pools=entry.get("Pools"),
            loose=entry.get("Loose"),
            author=entry.get("Author") or None,
            description=_clean(entry.get("Description")),
            size=size.get("formattedSize"),
            base_to_base=size.get("baseToBase"),
        ))
    return tuple(maps)


def by_file(file: str) -> VsrMap | None:
    file = file.lower()
    return next((m for m in all_maps() if m.file == file), None)


def search(query: str, limit: int = 25) -> list[VsrMap]:
    """Maps whose name or file contains the query, names that start with it first."""
    q = query.strip().lower()
    hits = [m for m in all_maps() if q in m.name.lower() or q in m.file]
    hits.sort(key=lambda m: (not m.name.lower().startswith(q), m.name.lower()))
    return hits[:limit]


def find(query: str) -> VsrMap | None:
    q = query.strip().lower()
    exact = next((m for m in all_maps() if q in (m.name.lower(), m.file)), None)
    return exact or next(iter(search(q, 1)), None)
