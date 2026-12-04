"""
rvc_pipeline.py — real-time Retrieval-based Voice Conversion.

Per chunk:
    audio (engine rate) → 16 kHz → contentvec features (+ optional FAISS
    retrieval) → pitch (FCPE or RMVPE) → RVC synthesizer → engine rate,
    stitched to the previous chunk with SOLA overlap-add.

Model code lives in rvc/lib/algorithm (vendored from Applio, MIT).
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
import urllib.request
import warnings
from math import gcd
from pathlib import Path
from typing import Optional

# Must precede torch/faiss imports: both bundle an OpenMP runtime.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import numpy as np
import torch
import torch.nn.functional as F
from scipy.signal import resample_poly

warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)

_BACKEND_DIR = Path(__file__).parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

logger = logging.getLogger("rvc_pipeline")

ASSETS_DIR = Path(os.environ.get("RVC_ASSETS_DIR") or (Path.home() / ".aivoicechanger" / "assets")).expanduser()
CONTENTVEC_DIR = ASSETS_DIR / "contentvec"
RMVPE_PATH = ASSETS_DIR / "rmvpe.onnx"

_HF = "https://huggingface.co"
CONTENTVEC_FILES = {
    "config.json": f"{_HF}/IAHispano/Applio/resolve/main/Resources/embedders/contentvec/config.json",
    "pytorch_model.bin": f"{_HF}/IAHispano/Applio/resolve/main/Resources/embedders/contentvec/pytorch_model.bin",
}
RMVPE_URL = f"{_HF}/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.onnx"

# FAISS bundles its own OpenMP runtime; keep its searches serialised and
# single-threaded so it never fights PyTorch's runtime.
_FAISS_LOCK = threading.Lock()

# Mel-scale bins for coarse F0 (RVC standard: 256 bins, 50–1100 Hz)
_F0_MIN, _F0_MAX = 50.0, 1100.0
_F0_MEL_MIN = 1127.0 * np.log(1.0 + _F0_MIN / 700.0)
_F0_MEL_MAX = 1127.0 * np.log(1.0 + _F0_MAX / 700.0)


def _get_device() -> torch.device:
    """CUDA when available, otherwise CPU.

    Apple's MPS backend is skipped on purpose: the engine loads and runs the
    model from worker threads, and MPS requires all work on the thread that
    created its context.
    """
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def _resample(audio: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    if sr_from == sr_to:
        return audio.astype(np.float32, copy=False)
    g = gcd(int(sr_from), int(sr_to))
    return resample_poly(audio, sr_to // g, sr_from // g).astype(np.float32)


def f0_to_coarse_fine(f0: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Hz → (coarse int bins 1–255, fine Hz) as RVC expects. Unvoiced → bin 1."""
    f0_mel = 1127.0 * np.log(1.0 + f0 / 700.0)
    voiced = f0_mel > 0
    f0_mel[voiced] = (f0_mel[voiced] - _F0_MEL_MIN) * 254.0 / (_F0_MEL_MAX - _F0_MEL_MIN) + 1.0
    f0_mel[f0_mel <= 1] = 1
    f0_mel[f0_mel > 255] = 255
    return np.rint(f0_mel).astype(np.int64), f0.astype(np.float32)


def _download(url: str, dest: Path, label: str) -> bool:
    if dest.exists():
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        logger.info("Downloading %s", label)
        req = urllib.request.Request(url, headers={"User-Agent": "RVC-Voicechanger"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as fh:
            while True:
                block = resp.read(1 << 20)
                if not block:
                    break
                fh.write(block)
        os.replace(tmp, dest)
        logger.info("%s downloaded (%d MB)", label, dest.stat().st_size // 1_000_000)
        return True
    except Exception as exc:
        logger.error("Failed to download %s: %s", label, exc)
        tmp.unlink(missing_ok=True)
        return False


class _RMVPE:
    """RMVPE pitch estimator running the ONNX export from VoiceConversionWebUI."""

    def __init__(self, path: Path):
        import librosa
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name
        self.mel_basis = librosa.filters.mel(sr=16000, n_fft=1024, n_mels=128, fmin=30, fmax=8000, htk=True).astype(np.float32)
        self.window = np.hanning(1025)[:-1].astype(np.float32)
        cents = 20 * np.arange(360) + 1997.3794084376191
        self.cents_mapping = np.pad(cents, (4, 4))

    def _mel(self, audio16: np.ndarray) -> np.ndarray:
        import librosa
        spec = librosa.stft(audio16, n_fft=1024, hop_length=160, win_length=1024, window=self.window, center=True, pad_mode="reflect")
        mag = np.abs(spec).astype(np.float32)
        return np.log(np.clip(self.mel_basis @ mag, 1e-5, None))

    def infer(self, audio16: np.ndarray, thred: float = 0.03) -> np.ndarray:
        mel = self._mel(audio16)                      # (128, frames)
        n_frames = mel.shape[-1]
        n_pad = 32 * ((n_frames - 1) // 32 + 1) - n_frames
        if n_pad > 0:
            mel = np.pad(mel, ((0, 0), (0, n_pad)), mode="constant")
        hidden = self.session.run([self.output_name], {self.input_name: mel[None].astype(np.float32)})[0]
        salience = hidden[0, :n_frames]                # (frames, 360)
        center = np.argmax(salience, axis=1)
        salience = np.pad(salience, ((0, 0), (4, 4)))
        idx = center[:, None] + np.arange(9)[None, :] + 0
        rows = np.arange(salience.shape[0])[:, None]
        weights = salience[rows, idx]
        cents = (weights * self.cents_mapping[idx]).sum(1) / np.maximum(weights.sum(1), 1e-8)
        cents[np.max(salience, axis=1) <= thred] = 0
        f0 = 10 * (2 ** (cents / 1200))
        f0[f0 == 10] = 0
        return f0.astype(np.float32)


class RVCPipeline:
    """Loads an RVC voice model and converts audio chunks in real time."""

    F0_METHODS = ("fcpe", "rmvpe")

    def __init__(self):
        self.device = _get_device()
        self._lock = threading.RLock()

        # Tunables (set by main.py / engine)
        self.index_rate = 0.75
        self.protect = 0.33
        self.filter_radius = 3
        self.pitch_semitones = 0
        self.f0_method = "fcpe"
        self.chunk_ms = 256
        self.crossfade_ms = 40
        self.extra_context_s = 0.35

        # Model state
        self.net_g = None
        self.tgt_sr = 40000
        self.version = "v2"
        self.use_f0 = True
        self._index = None
        self._big_npy = None
        self._model_name = ""
        self._ready = False
        self._last_infer_ms = 0.0

        # Shared models (loaded lazily, kept across voice changes)
        self._hubert = None
        self._fcpe = None
        self._rmvpe = None

        # Streaming state
        self._input_tail_cache = np.zeros(0, dtype=np.float32)
        self._sola_buffer = np.zeros(0, dtype=np.float32)

        self._f0_cache: Optional[np.ndarray] = None
        self._last_block = 0

        # Profiling on Apple Silicon and x86: 2 intra-op threads is fastest for
        # these small chunks; more threads add scheduling overhead.
        try:
            torch.set_num_threads(2)
        except Exception:
            pass

    # ── properties ────────────────────────────────────────────────────────────
    @property
    def is_loaded(self) -> bool:
        return self.net_g is not None

    @property
    def realtime_ready(self) -> bool:
        return self._ready

    @property
    def last_infer_ms(self) -> float:
        return self._last_infer_ms

    @property
    def backend_mode(self) -> str:
        return "neural" if self.is_loaded else "dsp"

    @property
    def model_name(self) -> str:
        return self._model_name

    def set_chunk_ms(self, chunk_ms: int):
        self.chunk_ms = int(max(128, min(1024, chunk_ms)))
        self.clear_tail()

    def set_f0_method(self, method: str):
        method = str(method or "fcpe").lower()
        self.f0_method = method if method in self.F0_METHODS else "fcpe"

    # ── assets ────────────────────────────────────────────────────────────────
    def download_rmvpe(self) -> str:
        if not _download(RMVPE_URL, RMVPE_PATH, "RMVPE"):
            raise RuntimeError("Could not download the RMVPE pitch model")
        return str(RMVPE_PATH)

    def _ensure_hubert(self):
        if self._hubert is not None:
            return self._hubert
        for name, url in CONTENTVEC_FILES.items():
            if not _download(url, CONTENTVEC_DIR / name, f"contentvec {name}"):
                raise RuntimeError("Could not download the contentvec speech model")
        from transformers import HubertConfig, HubertModel

        class HubertModelWithFinalProj(HubertModel):
            def __init__(self, config):
                super().__init__(config)
                self.final_proj = torch.nn.Linear(config.hidden_size, config.classifier_proj_size)

        config = HubertConfig.from_pretrained(str(CONTENTVEC_DIR))
        model = HubertModelWithFinalProj(config)
        state = torch.load(str(CONTENTVEC_DIR / "pytorch_model.bin"), map_location="cpu", weights_only=True)
        missing, unexpected = model.load_state_dict(state, strict=False)
        if missing:
            logger.debug("contentvec missing keys: %s", missing[:5])
        self._hubert = model.to(self.device).eval()
        return self._hubert

    def _ensure_fcpe(self):
        if self._fcpe is None:
            from torchfcpe import spawn_bundled_infer_model
            self._fcpe = spawn_bundled_infer_model(device=str(self.device))
        return self._fcpe

    def _ensure_rmvpe(self):
        if self._rmvpe is None:
            if not RMVPE_PATH.exists():
                self.download_rmvpe()
            self._rmvpe = _RMVPE(RMVPE_PATH)
        return self._rmvpe

    # ── model load / unload ───────────────────────────────────────────────────
    def load_model(self, pth_path: str, index_path: Optional[str] = None) -> bool:
        try:
            self._ensure_hubert()
            from rvc.lib.algorithm.synthesizers import Synthesizer

            # weights_only=True blocks pickle code execution from untrusted
            # voice models; standard RVC/Applio checkpoints load fine.
            cpt = torch.load(pth_path, map_location="cpu", weights_only=True)
            cfg = list(cpt["config"])
            weight = cpt["weight"]
            # spk_embed_dim stored in config can disagree with the embedding table
            if "emb_g.weight" in weight:
                cfg[-3] = weight["emb_g.weight"].shape[0]
            tgt_sr = int(cfg[-1]) if not isinstance(cpt.get("sr"), (int, float)) else int(cpt["sr"])
            if isinstance(cpt.get("sr"), str):
                tgt_sr = int(str(cpt["sr"]).lower().replace("k", "000"))
            version = str(cpt.get("version", "v1"))
            # Trust the weights over the label: community uploads mislabel
            # versions. v1 encoders take 256-dim features, v2 take 768.
            emb = weight.get("enc_p.emb_phone.weight")
            if emb is not None:
                version = "v2" if emb.shape[1] == 768 else "v1"
            use_f0 = bool(cpt.get("f0", 1))
            vocoder = cpt.get("vocoder", "HiFi-GAN")

            net_g = Synthesizer(
                *cfg,
                use_f0=use_f0,
                text_enc_hidden_dim=768 if version == "v2" else 256,
                vocoder=vocoder,
                randomized=False,
            )
            if hasattr(net_g, "enc_q"):
                del net_g.enc_q
            net_g.load_state_dict(weight, strict=False)
            net_g = net_g.to(self.device).eval().float()
            try:
                net_g.remove_weight_norm()
            except Exception:
                pass

            index, big_npy = self._load_faiss(index_path, 768 if version == "v2" else 256)

            with self._lock:
                self.net_g = net_g
                self.tgt_sr = tgt_sr
                self.version = version
                self.use_f0 = use_f0
                self._index, self._big_npy = index, big_npy
                self._model_name = Path(pth_path).stem
                self._ready = False
                self.clear_tail()
            self._warmup()
            logger.info("Loaded %s (%s, %d Hz, f0=%s, index=%s)", self._model_name, version, tgt_sr, use_f0, bool(index))
            return True
        except Exception as exc:
            logger.error("Failed to load model %s: %s", pth_path, exc, exc_info=True)
            self.unload_model()
            return False

    def _load_faiss(self, index_path: Optional[str], expected_dim: int):
        if not index_path or not Path(index_path).is_file():
            return None, None
        try:
            import faiss
            faiss.omp_set_num_threads(1)
            index = faiss.read_index(str(index_path))
            if index.d != expected_dim:
                logger.warning("Ignoring index %s: %d-dim, model expects %d", Path(index_path).name, index.d, expected_dim)
                return None, None
            big_npy = index.reconstruct_n(0, index.ntotal)
            return index, big_npy
        except Exception as exc:
            logger.warning("Could not load index %s: %s", index_path, exc)
            return None, None

    def _warmup(self):
        try:
            sr = 48000
            noise = (np.random.randn(int(sr * self.chunk_ms / 1000)) * 0.01).astype(np.float32)
            for _ in range(2):
                self.infer_chunk(noise, sr=sr, _warmup=True)
        except Exception as exc:
            logger.warning("Warm-up failed: %s", exc)
        finally:
            self.clear_tail()
            self._ready = self.is_loaded

    def clear_tail(self):
        with self._lock:
            self._input_tail_cache = np.zeros(0, dtype=np.float32)
            self._sola_buffer = np.zeros(0, dtype=np.float32)
            self._f0_cache = None

    def unload_model(self):
        with self._lock:
            self.net_g = None
            self._index = self._big_npy = None
            self._model_name = ""
            self._ready = False
            self.clear_tail()
        if self.device.type == "cuda":
            torch.cuda.empty_cache()

    # ── features ──────────────────────────────────────────────────────────────
    @torch.no_grad()
    def _extract_features(self, audio16: np.ndarray) -> torch.Tensor:
        model = self._ensure_hubert()
        x = torch.from_numpy(audio16).float().to(self.device)[None]
        out = model(x)["last_hidden_state"]          # (1, T, 768)
        if self.version == "v1":
            out = model.final_proj(out)              # (1, T, 256)
        return out

    def _apply_index(self, feats: torch.Tensor) -> torch.Tensor:
        if self._index is None or self.index_rate <= 0:
            return feats
        npy = feats[0].cpu().numpy().astype(np.float32)
        with _FAISS_LOCK:
            score, ix = self._index.search(npy, k=8)
        weight = np.square(1 / np.maximum(score, 1e-6))
        weight /= weight.sum(axis=1, keepdims=True)
        retrieved = np.sum(self._big_npy[ix] * np.expand_dims(weight, axis=2), axis=1)
        mixed = torch.from_numpy(retrieved).float().to(self.device)[None] * self.index_rate + feats * (1 - self.index_rate)
        return mixed

    def _extract_f0(self, audio16: np.ndarray, p_len: int) -> np.ndarray:
        if self.f0_method == "rmvpe":
            try:
                f0 = self._ensure_rmvpe().infer(audio16)
            except Exception as exc:
                logger.warning("RMVPE failed (%s); falling back to FCPE", exc)
                self.f0_method = "fcpe"
                return self._extract_f0(audio16, p_len)
        else:
            model = self._ensure_fcpe()
            x = torch.from_numpy(audio16).float().to(self.device)[None, :, None]
            f0 = model.infer(
                x, sr=16000, decoder_mode="local_argmax", threshold=0.006,
                f0_min=_F0_MIN, f0_max=_F0_MAX, interp_uv=False,
                output_interp_target_length=p_len,
            ).squeeze().cpu().numpy()
        f0 = np.asarray(f0, dtype=np.float32).reshape(-1)
        if len(f0) < p_len:
            f0 = np.pad(f0, (0, p_len - len(f0)))
        f0 = f0[:p_len]
        if self.filter_radius and self.filter_radius >= 3 and self.f0_method == "rmvpe":
            from scipy.signal import medfilt
            f0 = medfilt(f0, int(self.filter_radius) | 1).astype(np.float32)
        return f0

    def _f0_streaming(self, audio16: np.ndarray, p_len: int, skip_frames: int, sr: int) -> np.ndarray:
        """Pitch for a streaming window.

        Frames inside the skipped context only feed the encoder, so their pitch
        is reused from the previous window (shifted by one block); only the new
        audio plus a 100 ms margin is analysed. This halves pitch cost per chunk.
        """
        margin = 10
        fresh_from = max(0, skip_frames - margin)
        cache = self._f0_cache
        shift = int(round(self._last_block / sr * 100)) if self._last_block else 0
        if fresh_from == 0 or cache is None or shift <= 0 or len(cache) != p_len:
            f0 = self._extract_f0(audio16, p_len)
        else:
            tail = self._extract_f0(audio16[fresh_from * 160:], p_len - fresh_from)
            head = cache[shift:shift + fresh_from]
            if len(head) < fresh_from:
                head = np.pad(head, (0, fresh_from - len(head)))
            f0 = np.concatenate([head, tail]).astype(np.float32)
        self._f0_cache = f0.copy()
        return f0

    # ── inference ─────────────────────────────────────────────────────────────
    @torch.no_grad()
    def _neural_infer(self, audio: np.ndarray, sr: int, skip_head_samples: int = 0,
                      protect: Optional[float] = None, volume_envelope: float = 1.0) -> np.ndarray:
        protect = self.protect if protect is None else protect
        audio16 = _resample(audio, sr, 16000)
        p_len = len(audio16) // 160
        if p_len < 4:
            return np.zeros(0, dtype=np.float32)

        feats = self._extract_features(audio16)
        feats0 = feats.clone() if (self.use_f0 and protect < 0.5) else None
        feats = self._apply_index(feats)

        feats = F.interpolate(feats.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
        if feats0 is not None:
            feats0 = F.interpolate(feats0.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
        p_len = min(p_len, feats.shape[1])
        feats = feats[:, :p_len]

        skip_frames = int(skip_head_samples / sr * 100)
        skip_frames = max(0, min(skip_frames, p_len - 2))

        pitch = pitchf = None
        if self.use_f0:
            f0 = self._f0_streaming(audio16, p_len, skip_frames, sr)
            if self.pitch_semitones:
                f0 = np.where(f0 > 0, f0 * (2.0 ** (self.pitch_semitones / 12.0)), 0.0).astype(np.float32)
            coarse, fine = f0_to_coarse_fine(f0.copy())
            pitch = torch.from_numpy(coarse[:p_len]).to(self.device)[None]
            pitchf = torch.from_numpy(fine[:p_len]).to(self.device)[None]
            if feats0 is not None:
                feats0 = feats0[:, :p_len]
                mask = torch.where(pitchf > 0, torch.ones_like(pitchf), torch.full_like(pitchf, protect)).unsqueeze(-1)
                feats = feats * mask + feats0 * (1 - mask)

        lengths = torch.tensor([p_len], device=self.device).long()
        sid = torch.tensor([0], device=self.device).long()
        with self._lock:
            if self.net_g is None:
                return np.zeros(0, dtype=np.float32)
            if self.use_f0:
                out = self.net_g.infer(feats, lengths, pitch, pitchf, sid, skip_head=skip_frames)[0]
            else:
                out = self.net_g.infer(feats, lengths, sid=sid, skip_head=skip_frames)[0]
        y = out[0, 0].float().cpu().numpy()
        y = _resample(y, self.tgt_sr, sr)
        if volume_envelope != 1.0:
            y *= float(volume_envelope)
        return np.clip(y, -1.0, 1.0).astype(np.float32)

    def infer_chunk(self, audio: np.ndarray, sr: int = 44100, f0_method: Optional[str] = None,
                    protect: Optional[float] = None, volume_envelope: float = 1.0,
                    _warmup: bool = False) -> np.ndarray:
        """Convert one block with SOLA overlap-add against the previous block.

        The model sees `extra_context_s` of past input for stable features,
        then the output's leading region is phase-aligned to the tail kept
        from the last call and cross-faded with sin² windows.
        """
        if not self.is_loaded or (not self.realtime_ready and not _warmup):
            return audio.astype(np.float32, copy=False)
        if f0_method:
            self.set_f0_method(f0_method)

        start = time.perf_counter()
        block = len(audio)
        audio = audio.astype(np.float32, copy=False)
        if block != self._last_block:
            self._f0_cache = None
        self._last_block = block

        with self._lock:
            overlap = max(1, min(int(sr * self.crossfade_ms / 1000), block // 2))
            sola_search = max(1, sr // 100)
            extra = int(sr * self.extra_context_s)
            context = extra + overlap + sola_search

            if self._input_tail_cache.size < context:
                self._input_tail_cache = np.concatenate(
                    [np.zeros(context - self._input_tail_cache.size, np.float32), self._input_tail_cache])
            window = np.concatenate([self._input_tail_cache[-context:], audio])
            self._input_tail_cache = window[-context:].copy()

        # Skip slightly less context than we prepended: frame rounding makes
        # the model return a little less audio than the window holds, and the
        # crossfade region must contain real audio, never padding.
        margin = 3 * (sr // 100)
        try:
            converted = self._neural_infer(window, sr, skip_head_samples=max(0, extra - margin),
                                           protect=protect, volume_envelope=volume_envelope)
        except Exception as exc:
            logger.error("Neural infer error: %s", exc, exc_info=True)
            converted = window[extra:].copy()

        need = overlap + sola_search + block
        if len(converted) < need:
            converted = np.pad(converted, (need - len(converted), 0))
        converted = converted[-need:]

        with self._lock:
            offset = 0
            if self._sola_buffer.size == overlap:
                region = converted[:overlap + sola_search].astype(np.float64)
                nom = np.correlate(region, self._sola_buffer.astype(np.float64), mode="valid")
                den = np.sqrt(np.convolve(region ** 2, np.ones(overlap), mode="valid") + 1e-8)
                offset = int(np.argmax(nom / den))
            out = converted[offset:offset + block + overlap].copy()
            if len(out) < block + overlap:
                out = np.pad(out, (0, block + overlap - len(out)))
            if self._sola_buffer.size == overlap:
                t = np.linspace(0.0, 1.0, overlap, dtype=np.float32)
                fade_in = np.sin(0.5 * np.pi * t) ** 2
                out[:overlap] = out[:overlap] * fade_in + self._sola_buffer * (1.0 - fade_in)
            self._sola_buffer = out[block:block + overlap].copy()

        self._last_infer_ms = (time.perf_counter() - start) * 1000.0
        return out[:block]
