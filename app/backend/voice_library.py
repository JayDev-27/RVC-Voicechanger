"""
voice_library.py — curated RVC voices fetched from Hugging Face on demand.

Each entry points at a zip on Hugging Face containing a .pth checkpoint and,
usually, a FAISS .index. Installing downloads the zip, keeps only those two
files, and writes them to <models>/default/<id>/ with a voice.json that the
models manager reads for display name, category, pitch bridge and the
source to use for the character image.

Voice models of real people and copyrighted characters are community-made;
the app downloads them from their Hugging Face pages at the user's request.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger("voice_library")

_HF = "https://huggingface.co"
_JUUXN = "juuxn/RVCModels"
_ARKAN = "ArkanDash/rvc-genshin-impact"

# bridge_pitch assumes a typical male speaking voice: +12 for female voices,
# 0 for male ones. Users fine-tune with the Pitch slider.
CATALOG: list[dict] = [
    # ── Anime ────────────────────────────────────────────────────────────────
    {"id": "gojo", "name": "Satoru Gojo", "category": "Anime", "series": "Jujutsu Kaisen",
     "description": "Jujutsu Kaisen · Japanese voice (Yuichi Nakamura)", "bridge_pitch": 0,
     "repo": _JUUXN, "file": "SatoruGojo(YuichiNakamura).zip", "size_mb": 84,
     "image": {"anilist": "Satoru Gojo", "fandom": ["jujutsu-kaisen", "Satoru Gojo"]}, "starter": True},
    {"id": "naruto", "name": "Naruto Uzumaki", "category": "Anime", "series": "Naruto",
     "description": "Naruto · energetic young ninja", "bridge_pitch": 0,
     "repo": _JUUXN, "file": "NarutoUzumaki.zip", "size_mb": 92,
     "image": {"anilist": "Naruto Uzumaki", "fandom": ["naruto", "Naruto Uzumaki"]}},
    {"id": "itachi", "name": "Itachi Uchiha", "category": "Anime", "series": "Naruto",
     "description": "Naruto · calm, low voice", "bridge_pitch": 0,
     "repo": _JUUXN, "file": "ITACHI.zip", "size_mb": 86,
     "image": {"anilist": "Itachi Uchiha", "fandom": ["naruto", "Itachi Uchiha"]}},
    {"id": "goku", "name": "Son Goku", "category": "Anime", "series": "Dragon Ball",
     "description": "Dragon Ball Z", "bridge_pitch": 0,
     "repo": _JUUXN, "file": "DBZ_Goku_-_RVC.zip", "size_mb": 71,
     "image": {"anilist": "Son Goku", "fandom": ["dragonball", "Goku"]}},
    {"id": "luffy", "name": "Monkey D. Luffy", "category": "Anime", "series": "One Piece",
     "description": "One Piece · bright, playful", "bridge_pitch": 0,
     "repo": _JUUXN, "file": "luffy_e145.zip", "size_mb": 110,
     "image": {"anilist": "Monkey D. Luffy", "fandom": ["onepiece", "Monkey D. Luffy"]}},
    {"id": "levi", "name": "Levi Ackerman", "category": "Anime", "series": "Attack on Titan",
     "description": "Attack on Titan · cold and clipped", "bridge_pitch": 0,
     "repo": _JUUXN, "file": "levi.zip", "size_mb": 51,
     "image": {"anilist": "Levi Ackerman", "fandom": ["attackontitan", "Levi Ackerman"]}},
    # ── Genshin Impact (ArkanDash, MIT; Japanese voices) ─────────────────────
    {"id": "raiden", "name": "Raiden Shogun", "category": "Genshin Impact", "series": "Genshin Impact",
     "description": "Genshin Impact · Japanese voice", "bridge_pitch": 12,
     "repo": _ARKAN, "file": "prezipped/v2/raiden-jp 104 epochs 48k v2.zip", "size_mb": 365,
     "image": {"fandom": ["genshin-impact", "Raiden Shogun"]}, "starter": True},
    {"id": "hutao", "name": "Hu Tao", "category": "Genshin Impact", "series": "Genshin Impact",
     "description": "Genshin Impact · Japanese voice", "bridge_pitch": 12,
     "repo": _ARKAN, "file": "prezipped/v1/hutao-jp 100 epochs 40k.zip", "size_mb": 93,
     "image": {"fandom": ["genshin-impact", "Hu Tao"]}, "starter": True},
    {"id": "furina", "name": "Furina", "category": "Genshin Impact", "series": "Genshin Impact",
     "description": "Genshin Impact · Japanese voice", "bridge_pitch": 12,
     "repo": _ARKAN, "file": "prezipped/v2/furina-jp 275 epochs 48k v2.zip", "size_mb": 153,
     "image": {"fandom": ["genshin-impact", "Furina"]}, "starter": True},
    {"id": "nahida", "name": "Nahida", "category": "Genshin Impact", "series": "Genshin Impact",
     "description": "Genshin Impact · Japanese voice", "bridge_pitch": 12,
     "repo": _ARKAN, "file": "prezipped/v1/nahida-jp 100 epochs 40k.zip", "size_mb": 103,
     "image": {"fandom": ["genshin-impact", "Nahida"]}},
    {"id": "zhongli", "name": "Zhongli", "category": "Genshin Impact", "series": "Genshin Impact",
     "description": "Genshin Impact · Japanese voice", "bridge_pitch": 0,
     "repo": _ARKAN, "file": "prezipped/v1/zhongli-jp 100 epochs 40k.zip", "size_mb": 93,
     "image": {"fandom": ["genshin-impact", "Zhongli"]}},
    {"id": "klee", "name": "Klee", "category": "Genshin Impact", "series": "Genshin Impact",
     "description": "Genshin Impact · Japanese voice", "bridge_pitch": 12,
     "repo": _ARKAN, "file": "prezipped/v1/klee-jp 150 epochs 40k.zip", "size_mb": 77,
     "image": {"fandom": ["genshin-impact", "Klee"]}},
    {"id": "ayaka", "name": "Kamisato Ayaka", "category": "Genshin Impact", "series": "Genshin Impact",
     "description": "Genshin Impact · Japanese voice", "bridge_pitch": 12,
     "repo": _ARKAN, "file": "prezipped/v1/ayaka-jp 100 epochs 40k.zip", "size_mb": 106,
     "image": {"fandom": ["genshin-impact", "Kamisato Ayaka"]}},
    # ── Public figures ───────────────────────────────────────────────────────
    {"id": "trump", "name": "Donald Trump", "category": "Public Figures", "series": "",
     "description": "Public figure voice model. Don't use it to impersonate.", "bridge_pitch": 0,
     "repo": _JUUXN, "file": "Donald_Trump_(RVC_v2).zip", "size_mb": 243,
     "image": {"wikipedia": "Donald Trump"}, "starter": True},
]

BY_ID = {entry["id"]: entry for entry in CATALOG}


def entry_url(entry: dict) -> str:
    return f"{_HF}/{entry['repo']}/resolve/main/{urllib.parse.quote(entry['file'])}"


def entry_page(entry: dict) -> str:
    return f"{_HF}/{entry['repo']}/blob/main/{urllib.parse.quote(entry['file'])}"


class VoiceLibrary:
    def __init__(self, models_dir: Path, on_event: Optional[Callable[[dict], None]] = None):
        self.default_dir = Path(models_dir) / "default"
        self.default_dir.mkdir(parents=True, exist_ok=True)
        self.on_event = on_event or (lambda _e: None)
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._queue_lock = threading.Lock()   # one download at a time

    # ── state ────────────────────────────────────────────────────────────────
    def installed(self, voice_id: str) -> bool:
        folder = self.default_dir / voice_id
        return folder.is_dir() and any(folder.glob("*.pth"))

    def listing(self) -> list[dict]:
        out = []
        for entry in CATALOG:
            job = self._jobs.get(entry["id"])
            out.append({
                "id": entry["id"],
                "voice_id": f"default_{entry['id']}",
                "name": entry["name"],
                "category": entry["category"],
                "series": entry.get("series", ""),
                "description": entry["description"],
                "size_mb": entry["size_mb"],
                "starter": bool(entry.get("starter")),
                "source": entry["repo"],
                "page": entry_page(entry),
                "installed": self.installed(entry["id"]),
                "job": dict(job) if job else None,
            })
        return out

    def _emit(self, voice_id: str, **job):
        with self._lock:
            state = self._jobs.setdefault(voice_id, {})
            state.update(job)
            snapshot = dict(state)
        self.on_event({"type": "library_progress", "id": voice_id, **snapshot})

    # ── install / remove ─────────────────────────────────────────────────────
    def install_async(self, voice_id: str, on_done: Optional[Callable[[str, bool], None]] = None) -> bool:
        entry = BY_ID.get(voice_id)
        if entry is None:
            raise KeyError(voice_id)
        with self._lock:
            job = self._jobs.get(voice_id)
            if job and job.get("state") in ("queued", "downloading", "installing"):
                return False
        self._emit(voice_id, state="queued", progress=0.0, error=None)

        def run():
            with self._queue_lock:
                ok = self._install(entry)
            if on_done:
                on_done(voice_id, ok)

        threading.Thread(target=run, daemon=True, name=f"library-{voice_id}").start()
        return True

    def _install(self, entry: dict) -> bool:
        voice_id = entry["id"]
        if self.installed(voice_id):
            self._emit(voice_id, state="installed", progress=1.0)
            return True
        tmp_dir = Path(tempfile.mkdtemp(prefix="rvc-voice-"))
        zip_path = tmp_dir / "voice.zip"
        try:
            self._emit(voice_id, state="downloading", progress=0.0)
            self._download(entry_url(entry), zip_path, voice_id)
            self._emit(voice_id, state="installing", progress=1.0)
            self._extract(zip_path, voice_id, entry)
            self._emit(voice_id, state="installed", progress=1.0)
            logger.info("Installed voice %s", voice_id)
            return True
        except Exception as exc:
            logger.error("Install of %s failed: %s", voice_id, exc)
            shutil.rmtree(self.default_dir / voice_id, ignore_errors=True)
            self._emit(voice_id, state="error", error=str(exc)[:200])
            return False
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _download(self, url: str, dest: Path, voice_id: str, attempts: int = 6):
        """Download with retries that resume from where the transfer stopped
        (HTTP Range), so flaky connections don't restart large voices."""
        total = 0
        last_emit = 0.0
        for attempt in range(1, attempts + 1):
            have = dest.stat().st_size if dest.exists() else 0
            headers = {"User-Agent": "RVC-Voicechanger"}
            if have:
                headers["Range"] = f"bytes={have}-"
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    if have and resp.status != 206:
                        have = 0                      # server ignored Range; start over
                    length = int(resp.headers.get("Content-Length") or 0)
                    total = total or (have + length if length else 0)
                    with open(dest, "ab" if have else "wb") as fh:
                        done = have
                        while True:
                            block = resp.read(1 << 20)
                            if not block:
                                break
                            fh.write(block)
                            done += len(block)
                            if total:
                                frac = done / total
                                if frac - last_emit >= 0.02:
                                    last_emit = frac
                                    self._emit(voice_id, state="downloading", progress=round(min(frac, 1.0), 3))
                if not total or dest.stat().st_size >= total:
                    return
                raise IOError("connection closed early")
            except Exception as exc:
                if attempt == attempts:
                    raise
                logger.warning("Download of %s interrupted (%s); resuming (attempt %d/%d)", voice_id, exc, attempt + 1, attempts)
                self._emit(voice_id, state="downloading", progress=round(last_emit, 3), error=None)
                threading.Event().wait(min(2 * attempt, 10))

    @staticmethod
    def _feature_dim(pth_file: Path) -> Optional[int]:
        try:
            import torch
            weight = torch.load(str(pth_file), map_location="cpu", weights_only=True).get("weight", {})
            emb = weight.get("enc_p.emb_phone.weight")
            return int(emb.shape[1]) if emb is not None else None
        except Exception:
            return None

    @staticmethod
    def _index_dim(index_file: Path) -> Optional[int]:
        try:
            import faiss
            return int(faiss.read_index(str(index_file)).d)
        except Exception:
            return None

    def _extract(self, zip_path: Path, voice_id: str, entry: dict):
        dest = self.default_dir / voice_id
        staging = dest.with_name(f".{voice_id}.staging")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        with zipfile.ZipFile(zip_path) as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            pths = [m for m in members if m.filename.lower().endswith(".pth") and not Path(m.filename).name.startswith(("G_", "D_", "._"))]
            indexes = [m for m in members if m.filename.lower().endswith(".index") and "trained" not in Path(m.filename).name.lower()
                       and not Path(m.filename).name.startswith("._")]
            if not indexes:
                indexes = [m for m in members if m.filename.lower().endswith(".index") and not Path(m.filename).name.startswith("._")]
            if not pths:
                raise ValueError("Archive has no voice model (.pth)")
            # Prefer the largest .pth (inference weights) and largest added_ index
            pth = max(pths, key=lambda m: m.file_size)
            # Never trust archive paths; write under fixed safe names
            with zf.open(pth) as src, open(staging / f"{voice_id}.pth", "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
            # Some archives ship both a v1 and a v2 index: keep the one whose
            # dimension matches the model (largest first among matches).
            want = self._feature_dim(staging / f"{voice_id}.pth")
            for member in sorted(indexes, key=lambda m: m.file_size, reverse=True):
                candidate = staging / f"{voice_id}.index"
                with zf.open(member) as src, open(candidate, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                if want is None or self._index_dim(candidate) == want:
                    break
                candidate.unlink(missing_ok=True)
        meta = {
            "name": entry["name"],
            "category": entry["category"],
            "description": entry["description"],
            "bridge_pitch": entry["bridge_pitch"],
            "icon": "".join(w[0] for w in entry["name"].split()[:3]).upper(),
            "image": entry.get("image"),
            "source": entry_page(entry),
        }
        (staging / "voice.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        shutil.rmtree(dest, ignore_errors=True)
        os.replace(staging, dest)

    def remove(self, voice_id: str) -> bool:
        if voice_id not in BY_ID:
            return False
        shutil.rmtree(self.default_dir / voice_id, ignore_errors=True)
        with self._lock:
            self._jobs.pop(voice_id, None)
        return True

    def install_starter(self, on_done: Optional[Callable[[str, bool], None]] = None) -> list[str]:
        started = []
        for entry in CATALOG:
            if entry.get("starter") and not self.installed(entry["id"]):
                if self.install_async(entry["id"], on_done):
                    started.append(entry["id"])
        return started
