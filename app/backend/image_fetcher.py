"""
image_fetcher.py — finds a picture for a voice.

Sources, tried in order:
    explicit spec from voice.json (Fandom wiki icon/profile art, then
    AniList, Wikipedia)  →  for imported models: AniList (strict name match)
    →  Wikipedia
    (free images, good for public figures)

A spec in voice.json may contain any of:
    {"anilist": "Satoru Gojo"}
    {"fandom": ["genshin-impact", "Raiden Shogun"]}
    {"wikipedia": "Donald Trump"}
    {"url": "https://…"}
Imported models have no spec; their display name goes through the generic
chain, and anything not matched confidently is left for the user to set.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
import urllib.request
from typing import Optional

logger = logging.getLogger("image_fetcher")

_UA = {"User-Agent": "RVC-Voicechanger/1.2 (voice avatar lookup)"}
_MIN_BYTES = 1500
_MAX_BYTES = 8 * 1024 * 1024


def _get_json(url: str, data: Optional[bytes] = None, headers: Optional[dict] = None):
    req = urllib.request.Request(url, data=data, headers={**_UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download(url: str) -> Optional[bytes]:
    try:
        req = urllib.request.Request(url, headers=_UA)
        with urllib.request.urlopen(req, timeout=15) as resp:
            ctype = resp.headers.get("Content-Type", "")
            if ctype and not ctype.startswith("image/"):
                return None
            data = resp.read(_MAX_BYTES + 1)
        if _MIN_BYTES <= len(data) <= _MAX_BYTES:
            return data
    except Exception as exc:
        logger.debug("Image download failed %s: %s", url, exc)
    return None


def _dimensions(data: bytes) -> Optional[tuple[int, int]]:
    """Width/height from PNG, JPEG or WebP headers (no imaging library)."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            chunk = data[12:16]
            if chunk == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
            if chunk == b"VP8 ":
                return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
            if chunk == b"VP8L":
                b = data[21:25]
                return 1 + (((b[1] & 0x3F) << 8) | b[0]), 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
        if data[:2] == b"\xff\xd8":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                length = int.from_bytes(data[i + 2:i + 4], "big")
                if marker in (0xC0, 0xC1, 0xC2):
                    return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
                i += 2 + length
    except Exception:
        pass
    return None


def _avatar_friendly(data: bytes) -> bool:
    """Reject tall full-body renders and tiny images; avatars are square."""
    dims = _dimensions(data)
    if not dims or not dims[0] or not dims[1]:
        return True
    w, h = dims
    return min(w, h) >= 96 and h / w <= 1.8


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", text.lower()) if t]


def _names_match(query: str, found: str) -> bool:
    """Every query word must line up with a word of the found name
    (prefix either way, so 'Gojo' matches 'Gojou')."""
    q, f = _tokens(query), _tokens(found)
    if not q or not f:
        return False
    return all(any(a.startswith(b) or b.startswith(a) for b in f if len(b) >= 2) for a in q if len(a) >= 2)


def anilist(name: str, strict: bool = True) -> Optional[str]:
    query = "query($s:String){Character(search:$s){name{full native alternative} image{large}}}"
    try:
        body = json.dumps({"query": query, "variables": {"s": name}}).encode()
        data = _get_json("https://graphql.anilist.co", data=body, headers={"Content-Type": "application/json", "Accept": "application/json"})
        char = (data.get("data") or {}).get("Character")
        if not char:
            return None
        names = [char["name"].get("full") or ""] + list(char["name"].get("alternative") or [])
        if strict and not any(_names_match(name, n) for n in names if n):
            return None
        return (char.get("image") or {}).get("large")
    except Exception as exc:
        logger.debug("AniList lookup failed for %s: %s", name, exc)
        return None


def fandom(wiki: str, title: str) -> Optional[str]:
    api = f"https://{wiki}.fandom.com/api.php"
    try:
        # Square character icons first (Genshin and many game wikis use these)
        icon = f"File:{title.replace(' ', '_')}_Icon.png"
        data = _get_json(f"{api}?action=query&titles={urllib.parse.quote(icon)}&prop=imageinfo&iiprop=url&iiurlwidth=256&format=json")
        for page in data.get("query", {}).get("pages", {}).values():
            info = (page.get("imageinfo") or [{}])[0]
            if info.get("thumburl") or info.get("url"):
                return info.get("thumburl") or info.get("url")
        data = _get_json(f"{api}?action=query&titles={urllib.parse.quote(title)}&prop=pageimages&pithumbsize=400&format=json&redirects=1")
        for page in data.get("query", {}).get("pages", {}).values():
            src = page.get("thumbnail", {}).get("source")
            if src:
                return src
    except Exception as exc:
        logger.debug("Fandom lookup failed for %s/%s: %s", wiki, title, exc)
    return None


def wikipedia(title: str) -> Optional[str]:
    try:
        api = "https://en.wikipedia.org/w/api.php"
        data = _get_json(f"{api}?action=query&list=search&srsearch={urllib.parse.quote(title)}&srlimit=1&format=json")
        hits = data.get("query", {}).get("search", [])
        if not hits:
            return None
        page_title = hits[0]["title"]
        if not _names_match(title, page_title):
            return None
        data = _get_json(f"{api}?action=query&titles={urllib.parse.quote(page_title)}&prop=pageimages&pithumbsize=400&format=json")
        for page in data.get("query", {}).get("pages", {}).values():
            src = page.get("thumbnail", {}).get("source")
            if src:
                return src
    except Exception as exc:
        logger.debug("Wikipedia lookup failed for %s: %s", title, exc)
    return None


def find_image(name: str, spec: Optional[dict] = None) -> Optional[bytes]:
    """Return image bytes for a voice, or None if nothing matched confidently."""
    candidates: list[str] = []
    spec = spec or {}
    if spec.get("url"):
        candidates.append(spec["url"])
    # Fan wikis serve official profile art, which makes better avatars than
    # AniList's (often manga-panel) images; AniList is the fallback.
    if spec.get("fandom"):
        wiki, title = spec["fandom"]
        u = fandom(wiki, title)
        if u:
            candidates.append(u)
    if spec.get("anilist"):
        u = anilist(spec["anilist"], strict=False)
        if u:
            candidates.append(u)
    if spec.get("wikipedia"):
        u = wikipedia(spec["wikipedia"])
        if u:
            candidates.append(u)

    fallback = None
    for url in candidates:
        data = _download(url)
        if data:
            if _avatar_friendly(data):
                return data
            fallback = fallback or data   # keep it in case nothing better turns up
    if fallback:
        return fallback

    # Generic chain for imported models (strict matching only)
    clean = re.sub(r"(_e\d+.*|\d+epochs?.*|[_-]?v\d$|[_-]?rvc.*)$", "", name, flags=re.I).replace("_", " ").strip()
    if not clean or clean.lower() in ("original", "custom model"):
        return None
    for lookup in (lambda: anilist(clean, strict=True), lambda: wikipedia(clean)):
        url = lookup()
        if url:
            data = _download(url)
            if data:
                return data
    return None
