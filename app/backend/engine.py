"""
engine.py — real-time audio engine.

    mic ─► input gain ─┬─► dry (Original voice / voice changer off)
                       ├─► DSP rack: gate · HPF · compressor · pitch · reverb
                       └─► AI: gate · HPF · compressor ─► RVC worker ─► reverb
                                                 │
                         output gain ─► output device (e.g. a virtual cable)
                                    └─► optional monitor device (Hear Myself)

The sounddevice callback must never block, so AI conversion runs on a worker
thread that consumes fixed-size chunks and feeds an output FIFO.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from typing import Optional

import numpy as np
import sounddevice as sd
from pedalboard import Compressor, HighpassFilter, Limiter, NoiseGate, Pedalboard, Reverb

logger = logging.getLogger("engine")

_WAVE_POINTS = 96


class _Fifo:
    """Thread-safe float32 sample FIFO."""

    def __init__(self):
        self._chunks: deque[np.ndarray] = deque()
        self._size = 0
        self._lock = threading.Lock()

    def push(self, data: np.ndarray):
        if data.size == 0:
            return
        with self._lock:
            self._chunks.append(data.astype(np.float32, copy=False))
            self._size += data.size

    def pop(self, n: int) -> tuple[np.ndarray, bool]:
        """Return n samples; zero-padded (and flagged) if not enough are queued."""
        out = np.zeros(n, dtype=np.float32)
        filled = 0
        with self._lock:
            while filled < n and self._chunks:
                head = self._chunks[0]
                take = min(n - filled, head.size)
                out[filled:filled + take] = head[:take]
                filled += take
                if take == head.size:
                    self._chunks.popleft()
                else:
                    self._chunks[0] = head[take:]
            self._size -= filled
        return out, filled < n

    def trim_to(self, max_samples: int):
        with self._lock:
            while self._size > max_samples and self._chunks:
                drop = self._chunks.popleft()
                self._size -= drop.size

    def clear(self):
        with self._lock:
            self._chunks.clear()
            self._size = 0

    @property
    def size(self) -> int:
        return self._size


class _PitchShifter:
    """Low-latency streaming pitch shifter (two-tap rotating delay line).

    Two read heads sweep through a short delay buffer at a speed set by the
    pitch ratio; each fades in and out on a sin² window half a cycle apart, so
    one is always clean. Latency is about one window (~40 ms), which suits a
    live voice far better than look-ahead shifters.
    """

    def __init__(self, sample_rate: int, window_ms: float = 40.0):
        self.sr = sample_rate
        self.window = max(64, int(sample_rate * window_ms / 1000))
        self.size = self.window * 4
        self.buf = np.zeros(self.size, dtype=np.float32)
        self.write = 0
        self.phase = 0.0
        self.ratio = 1.0

    def set_semitones(self, semitones: float):
        self.ratio = float(2.0 ** (semitones / 12.0))

    def process(self, x: np.ndarray) -> np.ndarray:
        n = x.size
        if n == 0 or abs(self.ratio - 1.0) < 1e-4:
            return x
        idx = (self.write + np.arange(n)) % self.size
        self.buf[idx] = x
        # Delay sweeps from window→0 (ratio > 1) or 0→window (ratio < 1)
        step = (1.0 - self.ratio) / self.window
        phases = (self.phase + step * np.arange(1, n + 1)) % 1.0
        self.phase = float(phases[-1])
        out = np.zeros(n, dtype=np.float32)
        for offset in (0.0, 0.5):
            p = (phases + offset) % 1.0
            delay = p * self.window + 1.0
            pos = (self.write + np.arange(n) - delay) % self.size
            i0 = np.floor(pos).astype(np.int64)
            frac = (pos - i0).astype(np.float32)
            s0 = self.buf[i0 % self.size]
            s1 = self.buf[(i0 + 1) % self.size]
            gain = np.sin(np.pi * p).astype(np.float32) ** 2
            out += (s0 + (s1 - s0) * frac) * gain
        self.write = (self.write + n) % self.size
        return out


def _rms_level(x: np.ndarray) -> float:
    """RMS mapped from -60…0 dBFS onto 0…1 for meters."""
    if x.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(x))) + 1e-9)
    db = 20 * np.log10(rms)
    return float(np.clip((db + 60) / 60, 0.0, 1.0))


class AudioEngine:
    def __init__(self, rvc_pipeline=None):
        self.rvc = rvc_pipeline

        # Stream settings
        self.sample_rate = 48000
        self.buffer_size = 512
        self.input_device_idx: Optional[int] = None
        self.output_device_idx: Optional[int] = None
        self.monitor_device_idx: Optional[int] = None
        self._actual_rate = self.sample_rate

        # Behaviour
        self.hear_myself = False
        self.voice_changer_enabled = True
        self.rvc_mode = "dsp"
        self.rvc_enabled = False
        self.selected_voice = "original"
        self.voice_name = "Original"

        # DSP parameters
        self.pitch_semitones = 0.0
        self.reverb_room = 0.1
        self.reverb_damping = 0.5
        self.noise_gate_db = -40.0
        self.compressor_ratio = 4.0
        self.input_gain = 1.0
        self.output_gain = 1.0
        self.monitor_mix = 0.35

        self._board_lock = threading.Lock()
        self._build_boards()

        # Runtime state
        self._stream: Optional[sd.Stream] = None
        self._monitor_stream: Optional[sd.OutputStream] = None
        self._running = False
        self._ai_in: "queue.Queue[np.ndarray]" = queue.Queue()
        self._ai_out = _Fifo()
        self._monitor_fifo = _Fifo()
        self._worker: Optional[threading.Thread] = None
        self._worker_stop = threading.Event()
        self._load_gen = 0
        self._loading = False
        self._error: Optional[str] = None

        # Telemetry
        self._in_level = 0.0
        self._out_level = 0.0
        self._wave = np.zeros(_WAVE_POINTS, dtype=np.float32)
        self._drops = 0
        self._ai_primed = False

    # ── DSP boards ────────────────────────────────────────────────────────────
    def _build_boards(self):
        def cleanup():
            return [NoiseGate(threshold_db=float(self.noise_gate_db), ratio=10, attack_ms=1.0, release_ms=120.0),
                    HighpassFilter(cutoff_frequency_hz=80),
                    Compressor(threshold_db=-20, ratio=max(1.0, float(self.compressor_ratio)), attack_ms=5, release_ms=80)]

        def post():
            room = float(np.clip(self.reverb_room, 0, 1))
            return [Reverb(room_size=room, damping=float(np.clip(self.reverb_damping, 0, 1)), wet_level=room * 0.35, dry_level=1.0),
                    Limiter(threshold_db=-1.0)]

        with self._board_lock:
            self._dsp_pre = Pedalboard(cleanup())
            self._dsp_post = Pedalboard(post())
            if getattr(self, "_shifter", None) is None or self._shifter.sr != self._actual_rate:
                self._shifter = _PitchShifter(self._actual_rate)
            self._shifter.set_semitones(self.pitch_semitones)
            self._cleanup_board = Pedalboard(cleanup())
            self._post_board = Pedalboard(post())

    def _process(self, board: Pedalboard, x: np.ndarray) -> np.ndarray:
        with self._board_lock:
            y = board(x[None, :], self._actual_rate, reset=False)
        return y[0].astype(np.float32, copy=False)

    # ── devices ───────────────────────────────────────────────────────────────
    def _query_device(self, index: Optional[int], kind: str) -> Optional[dict]:
        try:
            return dict(sd.query_devices(index, kind) if index is not None else sd.query_devices(kind=kind))
        except Exception:
            return None

    def get_devices(self):
        try:
            devices = sd.query_devices()
            hostapis = sd.query_hostapis()
        except Exception as exc:
            logger.error("Device query failed: %s", exc)
            return {"inputs": [], "outputs": [], "default_input": None, "default_output": None}
        try:
            default_in, default_out = sd.default.device
        except Exception:
            default_in = default_out = None
        inputs, outputs = [], []
        for i, d in enumerate(devices):
            api = hostapis[d["hostapi"]]["name"] if d.get("hostapi") is not None else ""
            entry = {"index": i, "name": d["name"], "hostapi": api,
                     "default_samplerate": int(d.get("default_samplerate") or 48000)}
            if d.get("max_input_channels", 0) > 0:
                inputs.append({**entry, "channels": d["max_input_channels"], "is_default": i == default_in})
            if d.get("max_output_channels", 0) > 0:
                outputs.append({**entry, "channels": d["max_output_channels"], "is_default": i == default_out})
        return {"inputs": inputs, "outputs": outputs,
                "default_input": default_in if isinstance(default_in, int) and default_in >= 0 else None,
                "default_output": default_out if isinstance(default_out, int) and default_out >= 0 else None}

    @staticmethod
    def _norm_index(index) -> Optional[int]:
        if index in (None, "", "default", -1, "-1"):
            return None
        return int(index)

    def set_input_device(self, index):
        self.input_device_idx = self._norm_index(index)
        self._restart_stream()

    def set_output_device(self, index):
        self.output_device_idx = self._norm_index(index)
        self._restart_stream()

    def set_monitor_device(self, index):
        self.monitor_device_idx = self._norm_index(index)
        if self._running:
            self._stop_monitor_stream()
            self._start_monitor_stream()

    # ── parameters ────────────────────────────────────────────────────────────
    def set_pitch(self, semitones: float):
        self.pitch_semitones = float(np.clip(semitones, -24, 24))
        if self.rvc is not None:
            self.rvc.pitch_semitones = int(round(self.pitch_semitones))
        self._build_boards()

    def set_reverb(self, room_size: float, damping: float = 0.5):
        self.reverb_room, self.reverb_damping = float(room_size), float(damping)
        self._build_boards()

    def set_noise_gate(self, threshold_db: float):
        self.noise_gate_db = float(threshold_db)
        self._build_boards()

    def set_compressor(self, ratio: float, threshold_db: float = -20):
        self.compressor_ratio = float(ratio)
        self._build_boards()

    def set_input_volume(self, percent: float):
        self.input_gain = float(np.clip(percent, 0, 200)) / 100.0

    def set_output_volume(self, percent: float):
        self.output_gain = float(np.clip(percent, 0, 200)) / 100.0

    def set_monitor_mix(self, percent: float):
        self.monitor_mix = float(np.clip(percent, 0, 100)) / 100.0

    def set_hear_myself(self, enabled: bool):
        self.hear_myself = bool(enabled)
        if self._running:
            if self.hear_myself:
                self._start_monitor_stream()
            else:
                self._stop_monitor_stream()

    def set_voice_changer(self, enabled: bool):
        self.voice_changer_enabled = bool(enabled)

    def set_rvc_enabled(self, enabled: bool):
        self.set_rvc_mode("ai" if enabled else "dsp")

    def set_rvc_mode(self, mode: str):
        self.rvc_mode = "ai" if mode == "ai" else "dsp"
        self.rvc_enabled = self.rvc_mode == "ai" and self.rvc is not None and self.rvc.is_loaded
        self._reset_ai_buffers()

    def set_buffer_size(self, size: int):
        self.buffer_size = int(np.clip(size, 64, 4096))
        self._restart_stream()

    def set_sample_rate(self, rate: int):
        self.sample_rate = int(rate)
        self._restart_stream()

    def _chunk_samples(self) -> int:
        chunk_ms = getattr(self.rvc, "chunk_ms", 256) if self.rvc else 256
        return int(self._actual_rate * chunk_ms / 1000)

    def _reset_ai_buffers(self):
        while not self._ai_in.empty():
            try:
                self._ai_in.get_nowait()
            except queue.Empty:
                break
        self._ai_out.clear()
        self._ai_primed = False
        if self.rvc is not None:
            self.rvc.clear_tail()

    # ── voices ────────────────────────────────────────────────────────────────
    def select_voice(self, voice_id: str, voice_data: dict = None, preferred_mode: Optional[str] = None):
        self.selected_voice = voice_id or "original"
        self.voice_name = (voice_data or {}).get("name", "Original") if voice_data else "Original"
        self._load_gen += 1
        gen = self._load_gen

        if self.selected_voice == "original" or not voice_data or not voice_data.get("path") or self.rvc is None:
            self.rvc_mode = "dsp"
            self.rvc_enabled = False
            self._loading = False
            self.set_pitch(0)
            if self.rvc is not None:
                threading.Thread(target=self.rvc.unload_model, daemon=True, name="rvc-unload").start()
            self._reset_ai_buffers()
            return

        # Use bridge_pitch from model metadata (models_manager): +12 for
        # female voices, 0 for male/unknown, assuming a typical male input.
        self.set_pitch(int(voice_data.get("bridge_pitch", 0)))
        self.rvc_mode = "ai" if preferred_mode in (None, "ai") else "dsp"
        self.rvc_enabled = False
        self._loading = True
        self._reset_ai_buffers()

        def _load():
            ok = self.rvc.load_model(voice_data.get("path"), voice_data.get("index"))
            if gen != self._load_gen:
                return  # a newer selection superseded this load
            self._loading = False
            if not ok:
                self._error = f"Could not load {self.voice_name}"
                self.rvc_mode = "dsp"
            self.rvc_enabled = bool(ok) and self.rvc_mode == "ai"
            self._reset_ai_buffers()

        threading.Thread(target=_load, daemon=True, name="rvc-load").start()

    # ── AI worker ─────────────────────────────────────────────────────────────
    def _rvc_worker(self):
        pending = np.zeros(0, dtype=np.float32)
        while not self._worker_stop.is_set():
            try:
                block = self._ai_in.get(timeout=0.1)
            except queue.Empty:
                continue
            pending = np.concatenate([pending, block])
            n = self._chunk_samples()
            while pending.size >= n and not self._worker_stop.is_set():
                chunk, pending = pending[:n], pending[n:]
                if not (self.rvc_enabled and self.rvc is not None and self.rvc.realtime_ready):
                    continue
                try:
                    y = self.rvc.infer_chunk(chunk, sr=self._actual_rate)
                    y = self._process(self._post_board, y)
                    if y.size != n:
                        y = np.pad(y, (0, max(0, n - y.size)))[:n]
                except Exception as exc:
                    logger.error("RVC worker error: %s", exc, exc_info=True)
                    y = chunk
                self._ai_out.push(y)
                # Never let latency pile up if inference falls behind
                self._ai_out.trim_to(n * 3)

    # ── audio callback ────────────────────────────────────────────────────────
    def _audio_callback(self, indata, outdata, frames, time_info, status):
        if status and (status.input_overflow or status.output_underflow):
            self._drops += 1
        x = indata[:, 0].astype(np.float32) * self.input_gain
        self._in_level = _rms_level(x)

        try:
            if not self.voice_changer_enabled or self.selected_voice == "original":
                y = x
            elif self.rvc_mode == "ai" and self.rvc_enabled:
                self._ai_in.put_nowait(self._process(self._cleanup_board, x))
                y, short = self._ai_out.pop(frames)
                if short:
                    if self._ai_primed:
                        self._drops += 1
                elif not self._ai_primed:
                    self._ai_primed = True
            elif self.rvc_mode == "ai" and self._loading:
                y = np.zeros(frames, dtype=np.float32)   # silence while the model loads
            else:
                y = self._process(self._dsp_pre, x)
                y = self._shifter.process(y)
                y = self._process(self._dsp_post, y)
        except Exception as exc:
            logger.error("Audio callback error: %s", exc)
            y = np.zeros(frames, dtype=np.float32)

        y = np.clip(y * self.output_gain, -1.0, 1.0)
        outdata[:] = np.repeat(y[:, None], outdata.shape[1], axis=1)
        self._out_level = _rms_level(y)
        if frames >= 8:
            picks = y[np.linspace(0, frames - 1, 8).astype(int)]
            self._wave = np.concatenate([self._wave[8:], picks])
        if self._monitor_stream is not None:
            self._monitor_fifo.push(y * self.monitor_mix)
            self._monitor_fifo.trim_to(self._actual_rate // 4)

    # ── monitor ───────────────────────────────────────────────────────────────
    def _monitor_target(self) -> Optional[int]:
        target = self.monitor_device_idx
        if target is None:
            info = self._query_device(None, "output")
            target = info.get("index") if info else None
            if target is None:
                try:
                    target = sd.default.device[1]
                except Exception:
                    target = None
        out = self.output_device_idx
        if out is None:
            try:
                out = sd.default.device[1]
            except Exception:
                out = None
        # Monitoring onto the same device the voice already plays on is redundant
        return None if target is None or target == out else int(target)

    def _start_monitor_stream(self):
        if not self.hear_myself or self._monitor_stream is not None:
            return
        target = self._monitor_target()
        if target is None:
            return

        def _cb(outdata, frames, time_info, status):
            y, _ = self._monitor_fifo.pop(frames)
            outdata[:] = np.repeat(y[:, None], outdata.shape[1], axis=1)

        try:
            info = self._query_device(target, "output") or {}
            ch = max(1, min(2, int(info.get("max_output_channels", 2))))
            self._monitor_stream = sd.OutputStream(device=target, samplerate=self._actual_rate, blocksize=self.buffer_size,
                                                   channels=ch, dtype="float32", callback=_cb, latency="low")
            self._monitor_stream.start()
        except Exception as exc:
            logger.warning("Monitor stream failed: %s", exc)
            self._monitor_stream = None

    def _stop_monitor_stream(self):
        stream, self._monitor_stream = self._monitor_stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self._monitor_fifo.clear()

    # ── lifecycle ─────────────────────────────────────────────────────────────
    def _resolve_rate(self, in_dev, out_dev) -> int:
        candidates = [self.sample_rate, 48000, 44100]
        info = self._query_device(in_dev, "input")
        if info and info.get("default_samplerate"):
            candidates.append(int(info["default_samplerate"]))
        for rate in dict.fromkeys(candidates):
            try:
                sd.check_input_settings(device=in_dev, channels=1, samplerate=rate)
                sd.check_output_settings(device=out_dev, samplerate=rate)
                return int(rate)
            except Exception:
                continue
        raise RuntimeError("No sample rate supported by both the input and output device")

    def start(self):
        if self._running:
            return
        self._error = None
        in_dev, out_dev = self.input_device_idx, self.output_device_idx
        try:
            self._actual_rate = self._resolve_rate(in_dev, out_dev)
            out_info = self._query_device(out_dev, "output") or {}
            out_ch = max(1, min(2, int(out_info.get("max_output_channels", 2))))
            self._build_boards()
            self._reset_ai_buffers()
            self._stream = sd.Stream(device=(in_dev, out_dev), samplerate=self._actual_rate, blocksize=self.buffer_size,
                                     channels=(1, out_ch), dtype="float32", callback=self._audio_callback, latency="low")
            self._worker_stop.clear()
            self._worker = threading.Thread(target=self._rvc_worker, daemon=True, name="rvc-worker")
            self._worker.start()
            self._stream.start()
            self._running = True
            self._drops = 0
            self._start_monitor_stream()
            logger.info("Engine started at %d Hz, buffer %d", self._actual_rate, self.buffer_size)
        except Exception as exc:
            self._error = str(exc)
            self.stop()
            raise RuntimeError(f"Could not start audio: {exc}") from exc

    def stop(self):
        self._running = False
        self._worker_stop.set()
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self._stop_monitor_stream()
        if self._worker is not None:
            self._worker.join(timeout=1.0)
            self._worker = None
        self._reset_ai_buffers()
        self._in_level = self._out_level = 0.0
        self._wave[:] = 0

    def _restart_stream(self):
        if self._running:
            self.stop()
            try:
                self.start()
            except Exception as exc:
                logger.error("Restart failed: %s", exc)

    # ── status ────────────────────────────────────────────────────────────────
    def get_status(self) -> dict:
        rvc = self.rvc
        infer_ms = round(getattr(rvc, "last_infer_ms", 0.0), 1) if rvc else 0.0
        chunk_ms = getattr(rvc, "chunk_ms", 256) if rvc else 256
        rate = self._actual_rate if self._running else self.sample_rate
        latency = (self.buffer_size / rate) * 2000
        if self.rvc_mode == "ai" and self.rvc_enabled:
            latency += chunk_ms + infer_ms
        if not self.voice_changer_enabled or self.selected_voice == "original":
            backend = "bypass"
        elif self.rvc_mode == "ai":
            backend = "ai"
        else:
            backend = "dsp"
        return {
            "running": self._running,
            "sample_rate": rate,
            "buffer_size": self.buffer_size,
            "latency_ms": round(latency, 1) if self._running else 0.0,
            "input_level": round(self._in_level, 3),
            "output_level": round(self._out_level, 3),
            "waveform": [round(float(v), 3) for v in self._wave],
            "drops": self._drops,
            "backend": backend,
            "voice_changer_enabled": self.voice_changer_enabled,
            "hear_myself": self.hear_myself,
            "rvc_mode": self.rvc_mode,
            "rvc_enabled": self.rvc_enabled,
            "rvc_loaded": bool(rvc and rvc.is_loaded),
            "rvc_loading": self._loading,
            "rvc_ready": bool(rvc and rvc.realtime_ready),
            "rvc_infer_ms": infer_ms,
            "rvc_chunk_ms": chunk_ms,
            "selected_voice": self.selected_voice,
            "voice_name": self.voice_name,
            "pitch_semitones": self.pitch_semitones,
            "input_device": self.input_device_idx,
            "output_device": self.output_device_idx,
            "monitor_device": self.monitor_device_idx,
            "error": self._error,
        }
