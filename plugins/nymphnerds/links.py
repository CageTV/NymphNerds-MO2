"""Parsing of nymphnerds:// "Mod Manager Download" links.

Format (mirrors Nexus nxm:// links):

    nymphnerds://<game>/mods/<mod_id>/files/<file name, URL-encoded>

<game> is the Nexus-style game domain, e.g. "skyrimspecialedition"; <mod_id> is the mod's id on
nymphnerds.com and the file is the download's exact file name.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlsplit

SCHEME = "nymphnerds"


class LinkError(ValueError):
    pass


@dataclass(frozen=True)
class DownloadLink:
    game: str
    mod_id: int
    file: str
    key: str = ""
    expires: str = ""
    raw: str = ""


def parse_link(text: str) -> DownloadLink:
    text = (text or "").strip().strip('"')
    parts = urlsplit(text)
    if parts.scheme.lower() != SCHEME:
        raise LinkError(f"Not a {SCHEME}:// link: {text!r}")

    game = (parts.netloc or "").lower()
    segments = [s for s in parts.path.split("/") if s]
    if not game or len(segments) != 4 or segments[0] != "mods" or segments[2] != "files":
        raise LinkError(f"Malformed link: {text!r}")

    try:
        mod_id = int(segments[1])
    except ValueError as exc:
        raise LinkError(f"Mod id is not a number: {text!r}") from exc
    file = unquote(segments[3])
    if mod_id <= 0 or not file or "/" in file or "\\" in file or file.startswith("."):
        raise LinkError(f"Malformed link: {text!r}")

    query = parse_qs(parts.query)
    return DownloadLink(
        game=game,
        mod_id=mod_id,
        file=file,
        key=query.get("key", [""])[0],
        expires=query.get("expires", [""])[0],
        raw=text,
    )
