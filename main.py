"""
AiVoiceChanger backend server for Electron and browser-based development.
"""

import os

# faiss-cpu and PyTorch each ship an OpenMP runtime; loading both in one
# process crashes inside FAISS/threaded inference unless duplicates are
# tolerated and OpenMP stays single-threaded. Electron sets these too; set
# them here so the backend is safe when launched directly.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import asyncio
import json
import logging
import re
import signal
import socket
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, File, Form, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from app.backend.config_manager import ConfigManager
from app.backend.engine import AudioEngine
from app.backend.models_manager import ModelsManager
from app.backend.rvc_pipeline import RVCPipeline
from app.backend.voice_library import VoiceLibrary

# Resolve directories relative to THIS FILE, not the process CWD.
# When Electron spawns Python with cwd=APP_ROOT the paths are the same, but
# resolving from __file__ guarantees correctness even if CWD drifts.
SCRIPT_DIR   = Path(__file__).resolve().parent
FRONTEND_DIR = (SCRIPT_DIR / "app" / "frontend").resolve()

# User data (voice models, images, soundboard).  The packaged app sets
# RVC_MODELS_DIR to a per-user writable folder so that models survive app
# updates and the app keeps working from read-only/translocated locations.
MODELS_DIR = Path(os.environ.get("RVC_MODELS_DIR") or (SCRIPT_DIR / "models")).expanduser().resolve()
MODELS_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("main")

parser = argparse.ArgumentParser(description="AiVoiceChanger backend server")
parser.add_argument("--port", type=int, default=0, help="Port to bind (0 = auto)")
parser.add_argument("--host", type=str, default="127.0.0.1")
parser.add_argument("--debug", action="store_true")
args, _ = parser.parse_known_args()

config = ConfigManager()
rvc = RVCPipeline()
engine = AudioEngine(rvc_pipeline=rvc)
_loop: Optional[asyncio.AbstractEventLoop] = None


def emit(payload: dict):
    """Broadcast from any thread (downloads, image lookups)."""
    if _loop is not None and _loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast(payload), _loop)


models = ModelsManager(str(MODELS_DIR), on_change=lambda: emit({"type": "models_refreshed"}))
library = VoiceLibrary(MODELS_DIR, on_event=emit)

engine.sample_rate = config.get("sample_rate", 48000)
engine.buffer_size = config.get("buffer_size", 512)
engine.hear_myself = config.get("hear_myself", False)
engine.voice_changer_enabled = config.get("voice_changer_enabled", True)
engine.rvc_mode = config.get("rvc_mode", "dsp")
engine.set_pitch(config.get("pitch_semitones", 0))
engine.set_reverb(config.get("reverb_room", 0.1), config.get("reverb_damping", 0.5))
engine.set_noise_gate(config.get("noise_gate_db", -40))
engine.set_compressor(config.get("compressor_ratio", 4.0))
engine.set_input_volume(config.get("input_volume", 100))
engine.set_output_volume(config.get("output_volume", 100))
engine.set_monitor_mix(config.get("monitor_mix", 35))
rvc.index_rate = config.get("index_rate", 0.75)
rvc.protect = config.get("protect", 0.33)
rvc.filter_radius = config.get("filter_radius", 3)
rvc.set_f0_method(config.get("rvc_f0_method", "fcpe"))
rvc.set_chunk_ms(config.get("rvc_chunk_ms", 256))
if config.get("input_device") is not None:
    engine.input_device_idx = config.get("input_device")
if config.get("output_device") is not None:
    engine.output_device_idx = config.get("output_device")
if config.get("monitor_device") is not None:
    engine.monitor_device_idx = config.get("monitor_device")

selected_voice = config.get("selected_voice", "original")
engine.select_voice(
    selected_voice,
    models.get_voice_by_id(selected_voice),
    preferred_mode="dsp" if selected_voice == "original" else config.get("rvc_mode", "ai"),
)

active_connections: set[WebSocket] = set()

_UPLOAD_MAX_BYTES = 500 * 1024 * 1024        # 500 MB hard limit for model uploads
_INDEX_MAX_BYTES = 2 * 1024 * 1024 * 1024     # FAISS indexes can be large
_SOUND_MAX_BYTES = 50 * 1024 * 1024           # soundboard clips
_SOUND_EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac", ".webm"}


async def _read_limited(upload: UploadFile, limit: int) -> Optional[bytes]:
    """Read an upload in chunks; return None if it exceeds ``limit`` bytes."""
    chunks = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def broadcast(payload: dict):
    if not active_connections:
        return
    text = json.dumps(payload)
    dead = []
    for ws in list(active_connections):  # snapshot — safe against concurrent add/remove
        try:
            await ws.send_text(text)
        except Exception:
            dead.append(ws)
    for ws in dead:
        active_connections.discard(ws)


async def vu_broadcast_loop():
    while True:
        await asyncio.sleep(1 / 30)
        if active_connections:
            status = engine.get_status()
            await broadcast({"type": "vu_update", **status})


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _loop
    _loop = asyncio.get_running_loop()
    asyncio.create_task(vu_broadcast_loop())
    _start_starter_pack()
    yield
    engine.stop()


app = FastAPI(title="RVC Voicechanger", lifespan=lifespan)

# ── Local-only access control ────────────────────────────────────────────────
# The backend listens on loopback, but any web page the user visits can still
# send requests to 127.0.0.1.  Only the app's own UI (served from this server)
# and the Next.js dev server may talk to it.  WebSockets are not covered by
# CORS, so the Origin header is checked explicitly as well, and the Host header
# is validated to defeat DNS-rebinding attacks.
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
_ORIGIN_RE = re.compile(r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$")


def _origin_allowed(origin: Optional[str]) -> bool:
    # Electron file:// pages and non-browser clients send no Origin / "null".
    if origin in (None, "", "null", "file://"):
        return True
    return bool(_ORIGIN_RE.match(origin))


def _host_allowed(host: Optional[str]) -> bool:
    if not host:
        return False
    hostname = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    return hostname in _LOCAL_HOSTS


app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=_ORIGIN_RE.pattern,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _local_guard(request: Request, call_next):
    if not _host_allowed(request.headers.get("host")) or not _origin_allowed(request.headers.get("origin")):
        return JSONResponse({"error": "Forbidden"}, status_code=403)
    return await call_next(request)


# Mount static images directory for voice models
images_dir = MODELS_DIR / "images"
images_dir.mkdir(parents=True, exist_ok=True)
app.mount("/api/images", StaticFiles(directory=str(images_dir)), name="images")


@app.get("/api/voices")
async def get_voices():
    favorites = config.get("favorites", [])
    selected = config.get("selected_voice", "original")
    voices = models.get_voice_list()
    for voice in voices:
        voice["is_favorite"] = voice["id"] in favorites
        voice["active"] = voice["id"] == selected
    return JSONResponse(content=voices)


@app.get("/api/devices")
async def get_devices():
    return JSONResponse(content=engine.get_devices())


@app.get("/api/config")
async def get_config():
    return JSONResponse(content=config.all())


@app.get("/api/status")
async def get_status():
    return JSONResponse(content=engine.get_status())


@app.post("/api/config")
async def update_config(data: dict):
    config.update(data)
    # Live-apply engine-relevant fields if they arrive via the REST endpoint
    # (the WS handlers do this too, but Settings panel uses REST)
    if "pitch_semitones" in data:
        engine.set_pitch(float(data["pitch_semitones"]))
    if "reverb_room" in data or "reverb_damping" in data:
        engine.set_reverb(
            float(data.get("reverb_room", config.get("reverb_room", 0.1))),
            float(data.get("reverb_damping", config.get("reverb_damping", 0.5))),
        )
    if "noise_gate_db" in data:
        engine.set_noise_gate(float(data["noise_gate_db"]))
    if "compressor_ratio" in data:
        engine.set_compressor(float(data["compressor_ratio"]))
    if "index_rate" in data:
        rvc.index_rate = float(data["index_rate"])
    if "protect" in data:
        rvc.protect = float(data["protect"])
    if "input_volume" in data:
        engine.set_input_volume(float(data["input_volume"]))
    if "output_volume" in data:
        engine.set_output_volume(float(data["output_volume"]))
    if "monitor_mix" in data:
        engine.set_monitor_mix(float(data["monitor_mix"]))
    if "monitor_device" in data:
        engine.set_monitor_device(data["monitor_device"])
        config.set("monitor_device", None if data["monitor_device"] in ("", None) else int(data["monitor_device"]))
    if "hear_myself" in data:
        engine.set_hear_myself(bool(data["hear_myself"]))
    if "voice_changer_enabled" in data:
        engine.set_voice_changer(bool(data["voice_changer_enabled"]))
    if "rvc_mode" in data:
        engine.set_rvc_mode(str(data["rvc_mode"]))
    if "rvc_f0_method" in data:
        rvc.set_f0_method(str(data["rvc_f0_method"]))
    if "rvc_chunk_ms" in data:
        rvc.set_chunk_ms(int(data["rvc_chunk_ms"]))
        engine._reset_ai_buffers()
    if "sample_rate" in data:
        engine.set_sample_rate(int(data["sample_rate"]))
    if "buffer_size" in data:
        engine.set_buffer_size(int(data["buffer_size"]))
    if "input_device" in data:
        engine.set_input_device(data["input_device"])
    if "output_device" in data:
        engine.set_output_device(data["output_device"])
    return JSONResponse(content={"ok": True})


@app.post("/api/favorite/{voice_id}")
async def toggle_favorite(voice_id: str):
    if config.is_favorite(voice_id):
        config.remove_favorite(voice_id)
        return JSONResponse({"is_favorite": False})
    config.add_favorite(voice_id)
    return JSONResponse({"is_favorite": True})


@app.post("/api/upload-model")
async def upload_model(
    pth_file: UploadFile = File(...),
    index_file: Optional[UploadFile] = File(None),
    model_name: str = Form(default=""),
):
    try:
        pth_bytes = await _read_limited(pth_file, _UPLOAD_MAX_BYTES)
        if pth_bytes is None:
            return JSONResponse(
                content={"ok": False, "error": "Model file exceeds the 500 MB limit"},
                status_code=413,
            )
        index_bytes = None
        if index_file and index_file.filename:
            index_bytes = await _read_limited(index_file, _INDEX_MAX_BYTES)
            if index_bytes is None:
                return JSONResponse(
                    content={"ok": False, "error": "Index file exceeds the 2 GB limit"},
                    status_code=413,
                )
        voice = models.save_custom_model(
            pth_bytes=pth_bytes,
            pth_name=model_name or pth_file.filename or "custom_model",
            index_bytes=index_bytes,
            index_name=index_file.filename if index_file else None,
        )
        await broadcast({"type": "models_refreshed"})
        return JSONResponse(content={"ok": True, "voice": voice})
    except Exception as exc:
        logger.error("Upload error: %s", exc, exc_info=True)
        return JSONResponse(content={"ok": False, "error": str(exc)}, status_code=500)


@app.post("/api/import-model-paths")
async def import_model_paths(data: dict):
    pth_path = data.get("pth_path")
    if not pth_path:
        return JSONResponse(content={"ok": False, "error": "pth_path is required"}, status_code=400)
    try:
        voice = models.import_model_files(
            pth_path=pth_path,
            index_path=data.get("index_path"),
            model_name=data.get("model_name"),
        )
        await broadcast({"type": "models_refreshed"})
        return JSONResponse(content={"ok": True, "voice": voice})
    except Exception as exc:
        logger.error("Import error: %s", exc, exc_info=True)
        return JSONResponse(content={"ok": False, "error": str(exc)}, status_code=500)


# ── Voice library (Hugging Face) ─────────────────────────────────────────────
def _on_library_install(voice_id: str, ok: bool):
    if ok:
        models.refresh()
        emit({"type": "models_refreshed"})
    starters = [e for e in library.listing() if e["starter"]]
    if starters and all(e["installed"] for e in starters):
        config.set("library_starter_done", True)


def _start_starter_pack():
    """First launch: fetch a few popular voices in the background."""
    if config.get("library_starter_done", False):
        return
    started = library.install_starter(_on_library_install)
    if started:
        logger.info("Installing starter voices: %s", ", ".join(started))
    else:
        config.set("library_starter_done", True)


@app.get("/api/library")
async def get_library():
    from app.backend.voice_library import BY_ID
    entries = library.listing()
    for entry in entries:
        # Cover art is fetched once into the same file the installed voice
        # uses, so it carries over after installing.
        entry["image"] = models._image_url(entry["voice_id"])
        if not entry["image"]:
            spec = BY_ID[entry["id"]].get("image")
            models._trigger_image_download(entry["voice_id"], entry["name"], spec)
    return JSONResponse(content=entries)


@app.post("/api/library/{voice_id}/install")
async def install_library_voice(voice_id: str):
    try:
        started = library.install_async(voice_id, _on_library_install)
    except KeyError:
        return JSONResponse({"ok": False, "error": "Unknown voice"}, status_code=404)
    return JSONResponse({"ok": True, "started": started})


@app.delete("/api/library/{voice_id}")
async def remove_library_voice(voice_id: str):
    full_id = f"default_{voice_id}"
    if engine.selected_voice == full_id:
        engine.select_voice("original", None)
        config.set("selected_voice", "original")
    ok = library.remove(voice_id)
    if ok:
        models.refresh()
        await broadcast({"type": "models_refreshed"})
    return JSONResponse({"ok": ok})


# ── Voice images ────────────────────────────────────────────────────────────
_IMAGE_MAX_BYTES = 5 * 1024 * 1024
_IMAGE_MAGIC = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF", b"GIF8")


@app.post("/api/voice/{voice_id}/image")
async def upload_voice_image(voice_id: str, file: UploadFile = File(...)):
    data = await _read_limited(file, _IMAGE_MAX_BYTES)
    if data is None:
        return JSONResponse({"ok": False, "error": "Image exceeds the 5 MB limit"}, status_code=413)
    if not data.startswith(_IMAGE_MAGIC) or (data.startswith(b"RIFF") and data[8:12] != b"WEBP"):
        return JSONResponse({"ok": False, "error": "Use a JPG, PNG, WebP or GIF image"}, status_code=400)
    try:
        url = models.set_custom_image(voice_id, data)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)
    await broadcast({"type": "models_refreshed"})
    return JSONResponse({"ok": True, "image": url})


@app.delete("/api/voice/{voice_id}/image")
async def reset_voice_image(voice_id: str):
    try:
        models.clear_custom_image(voice_id)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)
    await broadcast({"type": "models_refreshed"})
    return JSONResponse({"ok": True})


@app.delete("/api/model/{voice_id}")
async def delete_model(voice_id: str):
    ok = models.delete_custom_model(voice_id)
    if ok:
        await broadcast({"type": "models_refreshed"})
    return JSONResponse(content={"ok": ok})


@app.post("/api/download-rmvpe")
async def download_rmvpe():
    loop = asyncio.get_event_loop()

    def _background():
        try:
            rvc.download_rmvpe()
            asyncio.run_coroutine_threadsafe(
                broadcast({"type": "rmvpe_downloaded", "ok": True}), loop
            )
        except Exception as exc:
            asyncio.run_coroutine_threadsafe(
                broadcast({"type": "rmvpe_downloaded", "ok": False, "error": str(exc)}), loop
            )

    threading.Thread(target=_background, daemon=True).start()
    return JSONResponse(content={"ok": True})


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    if not _host_allowed(websocket.headers.get("host")) or not _origin_allowed(websocket.headers.get("origin")):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    active_connections.add(websocket)
    await websocket.send_text(json.dumps({
        "type": "init",
        "config": config.all(),
        "status": engine.get_status(),
    }))

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
                if not isinstance(msg, dict):
                    raise ValueError("message must be a JSON object")
            except ValueError as exc:
                await websocket.send_text(json.dumps({"type": "error", "message": f"Bad message: {exc}"}))
                continue
            msg_type = msg.get("type")
            try:
                await _handle_ws_message(websocket, msg, msg_type)
            except (TypeError, ValueError) as exc:
                logger.warning("Rejected WS message %s: %s", msg_type, exc)
                await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))
    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected")
    except Exception as exc:
        logger.error("WebSocket error: %s", exc, exc_info=True)
    finally:
        active_connections.discard(websocket)


async def _handle_ws_message(websocket: WebSocket, msg: dict, msg_type: Optional[str]):
    if msg_type == "start_changer":
        try:
            engine.start()
            config.set("voice_changer_enabled", True)
            await websocket.send_text(json.dumps({"type": "started"}))
        except Exception as exc:
            await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))

    elif msg_type == "stop_changer":
        engine.stop()
        await websocket.send_text(json.dumps({"type": "stopped"}))

    elif msg_type == "select_voice":
        voice_id = msg.get("value")
        voice_data = models.get_voice_by_id(voice_id)
        preferred_mode = "dsp" if voice_id == "original" else "ai"
        engine.select_voice(voice_id, voice_data, preferred_mode=preferred_mode)
        config.set("selected_voice", voice_id)
        config.set("rvc_mode", preferred_mode)
        await websocket.send_text(json.dumps({
            "type": "voice_selected",
            "voice_id": voice_id,
            "rvc_enabled": engine.rvc_enabled,
            "backend_mode": rvc.backend_mode,
            "status": engine.get_status(),
        }))

    elif msg_type == "set_pitch":
        value = float(msg.get("value", 0))
        engine.set_pitch(value)
        config.set("pitch_semitones", value)

    elif msg_type == "set_reverb":
        value = float(msg.get("value", 0.1))
        damping = float(msg.get("damping", 0.5))
        engine.set_reverb(value, damping)
        config.update({"reverb_room": value, "reverb_damping": damping})

    elif msg_type == "set_noise_gate":
        value = float(msg.get("value", -40))
        engine.set_noise_gate(value)
        config.set("noise_gate_db", value)

    elif msg_type == "set_compressor":
        value = float(msg.get("value", 4.0))
        engine.set_compressor(value)
        config.set("compressor_ratio", value)

    elif msg_type == "set_index_rate":
        value = float(msg.get("value", 0.75))
        rvc.index_rate = value
        config.set("index_rate", value)

    elif msg_type == "set_protect":
        value = float(msg.get("value", 0.33))
        rvc.protect = value
        config.set("protect", value)

    elif msg_type == "set_filter_radius":
        value = int(msg.get("value", 3))
        rvc.filter_radius = value
        config.set("filter_radius", value)

    elif msg_type == "set_input_volume":
        value = float(msg.get("value", 100))
        engine.set_input_volume(value)
        config.set("input_volume", value)

    elif msg_type == "set_output_volume":
        value = float(msg.get("value", 100))
        engine.set_output_volume(value)
        config.set("output_volume", value)

    elif msg_type == "set_monitor_mix":
        value = float(msg.get("value", 35))
        engine.set_monitor_mix(value)
        config.set("monitor_mix", value)

    elif msg_type == "set_monitor_device":
        value = msg.get("value")
        engine.set_monitor_device(value)
        config.set("monitor_device", None if value in ("", None) else int(value))

    elif msg_type == "set_hear_myself":
        value = bool(msg.get("value", False))
        engine.set_hear_myself(value)
        config.set("hear_myself", value)

    elif msg_type == "set_voice_changer":
        value = bool(msg.get("value", True))
        engine.set_voice_changer(value)
        config.set("voice_changer_enabled", value)

    elif msg_type == "set_rvc_mode":
        mode = "ai" if msg.get("value") == "ai" else "dsp"
        engine.set_rvc_mode(mode)
        config.set("rvc_mode", mode)

    elif msg_type == "set_input_device":
        value = msg.get("value")
        engine.set_input_device(value)
        config.set("input_device", None if value in ("", None) else int(value))

    elif msg_type == "set_output_device":
        value = msg.get("value")
        engine.set_output_device(value)
        config.set("output_device", None if value in ("", None) else int(value))

    elif msg_type == "set_sample_rate":
        value = int(msg.get("value", 44100))
        engine.set_sample_rate(value)
        config.set("sample_rate", value)

    elif msg_type == "set_buffer_size":
        value = int(msg.get("value", 512))
        engine.set_buffer_size(value)
        config.set("buffer_size", value)

    elif msg_type == "set_rvc_chunk_ms":
        value = int(msg.get("value", 256))
        rvc.set_chunk_ms(value)
        engine._reset_ai_buffers()
        config.set("rvc_chunk_ms", value)

    elif msg_type == "set_f0_method":
        value = str(msg.get("value", "fcpe"))
        rvc.set_f0_method(value)
        config.set("rvc_f0_method", value)

    elif msg_type == "complete_onboarding":
        config.set("onboarding_completed", True)

    elif msg_type == "refresh_models":
        models.refresh()
        await websocket.send_text(json.dumps({"type": "models_refreshed"}))

def _shutdown(signum, frame):
    logger.info("Received signal %s, shutting down", signum)
    engine.stop()
    raise SystemExit(0)


signal.signal(signal.SIGTERM, _shutdown)
signal.signal(signal.SIGINT, _shutdown)


import uuid

soundboard_dir = MODELS_DIR / "soundboard"
soundboard_dir.mkdir(parents=True, exist_ok=True)
metadata_file = soundboard_dir / "metadata.json"

# Serve static audio files
app.mount("/api/soundboard/file", StaticFiles(directory=str(soundboard_dir)), name="soundboard_files")

def read_soundboard_metadata() -> list:
    if not metadata_file.exists():
        default_sounds = [
            {
                "id": "default_airhorn",
                "name": "Airhorn",
                "filename": "airhorn.mp3",
                "url": "https://www.myinstants.com/media/sounds/mlg-airhorn.mp3"
            },
            {
                "id": "default_vine_boom",
                "name": "Vine Boom",
                "filename": "vine-boom.mp3",
                "url": "https://www.myinstants.com/media/sounds/vine-boom.mp3"
            },
            {
                "id": "default_bruh",
                "name": "Bruh",
                "filename": "bruh.mp3",
                "url": "https://www.myinstants.com/media/sounds/bruh.mp3"
            },
            {
                "id": "default_sad_trombone",
                "name": "Sad Trombone",
                "filename": "sad-trombone.mp3",
                "url": "https://www.myinstants.com/media/sounds/sad-trombone.mp3"
            }
        ]
        try:
            with open(metadata_file, "w", encoding="utf-8") as f:
                json.dump(default_sounds, f, indent=2)
        except Exception as e:
            logger.error("Failed to write initial soundboard metadata: %s", e)
        return default_sounds
    try:
        with open(metadata_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def write_soundboard_metadata(data: list):
    try:
        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.error("Failed to write soundboard metadata: %s", e)

@app.get("/api/soundboard")
async def get_soundboard():
    return JSONResponse(content=read_soundboard_metadata())

@app.post("/api/soundboard/upload")
async def upload_soundboard(
    file: UploadFile = File(...),
    name: str = Form(...),
):
    try:
        file_ext = (Path(file.filename or "").suffix or ".mp3").lower()
        if file_ext not in _SOUND_EXTS:
            return JSONResponse(content={"error": f"Unsupported audio type: {file_ext}"}, status_code=400)
        content = await _read_limited(file, _SOUND_MAX_BYTES)
        if content is None:
            return JSONResponse(content={"error": "Sound file exceeds the 50 MB limit"}, status_code=413)
        sound_id = str(uuid.uuid4())
        filename = f"{sound_id}{file_ext}"
        dest_path = soundboard_dir / filename
        dest_path.write_bytes(content)
        name = (name or "").strip()[:80] or Path(file.filename or "Sound").stem[:80]
        
        metadata = read_soundboard_metadata()
        new_sound = {
            "id": sound_id,
            "name": name,
            "filename": filename,
            "url": f"/api/soundboard/file/{filename}"
        }
        metadata.append(new_sound)
        write_soundboard_metadata(metadata)
        
        return JSONResponse(content=metadata)
    except Exception as exc:
        logger.error("Soundboard upload error: %s", exc, exc_info=True)
        return JSONResponse(content={"error": str(exc)}, status_code=500)

@app.delete("/api/soundboard/{sound_id}")
async def delete_soundboard(sound_id: str):
    try:
        metadata = read_soundboard_metadata()
        updated_metadata = []
        for sound in metadata:
            if sound["id"] == sound_id:
                filename = sound.get("filename")
                if filename and not sound["id"].startswith("default_"):
                    filepath = (soundboard_dir / Path(filename).name).resolve()
                    if filepath.parent == soundboard_dir.resolve():
                        filepath.unlink(missing_ok=True)
            else:
                updated_metadata.append(sound)
        
        write_soundboard_metadata(updated_metadata)
        return JSONResponse(content=updated_metadata)
    except Exception as exc:
        logger.error("Soundboard delete error: %s", exc, exc_info=True)
        return JSONResponse(content={"error": str(exc)}, status_code=500)


@app.get("/{path:path}")
async def serve_frontend(path: str):
    # FRONTEND_DIR is resolved from __file__ — immune to CWD drift.
    # 1. Try to serve the exact requested file (JS chunks, CSS, images, etc.)
    # Resolve and confine to FRONTEND_DIR to block ../ path traversal.
    def _safe(candidate: Path) -> Optional[Path]:
        try:
            resolved = candidate.resolve()
            resolved.relative_to(FRONTEND_DIR)
        except (ValueError, OSError):
            return None
        return resolved if resolved.is_file() else None

    if path.startswith("api/"):
        return JSONResponse({"error": "Not found"}, status_code=404)

    file_path = _safe(FRONTEND_DIR / path)
    if file_path:
        return FileResponse(str(file_path))

    # 2. Try .html extension (e.g. /settings → settings.html)
    html_path = _safe(FRONTEND_DIR / (path + ".html"))
    if html_path:
        return FileResponse(str(html_path))

    # 3. SPA fallback — always serve index.html for client-side routes
    index_path = FRONTEND_DIR / "index.html"
    if index_path.is_file():
        return FileResponse(str(index_path))

    logger.warning("Frontend not found: %s (FRONTEND_DIR=%s)", path, FRONTEND_DIR)
    return JSONResponse(
        {"error": "Frontend not built. Run: cd ui && pnpm build"},
        status_code=404,
    )


def run_server(host: str, port: int):
    uvicorn.run(app, host=host, port=port, log_level="info" if args.debug else "warning")


def main():
    port = args.port if args.port else find_free_port()
    host = args.host
    thread = threading.Thread(target=run_server, args=(host, port), daemon=True, name="fastapi-server")
    thread.start()

    logger.info("Starting AiVoiceChanger backend on %s:%s", host, port)
    import urllib.request

    # Poll until uvicorn is accepting connections.
    # Python 3.14 + torch + onnxruntime cold-import can take 20–30 s on first
    # launch; 300 × 0.5 s gives a 150 s window which comfortably covers that.
    ready = False
    for _ in range(300):
        if not thread.is_alive():
            break
        try:
            urllib.request.urlopen(f"http://{host}:{port}/api/status", timeout=1)
            ready = True
            break
        except Exception:
            time.sleep(0.5)

    if not ready:
        logger.error("Backend failed to start on %s:%s", host, port)
        sys.exit(1)

    print(f"READY:{port}", flush=True)
    logger.info("Backend ready at http://%s:%s", host, port)


    thread.join()


if __name__ == "__main__":
    main()
