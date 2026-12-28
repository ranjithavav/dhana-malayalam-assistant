"""Mozhi TTS (Thara / Arjun) with a disk + memory audio cache.

Mozhi-TTS by Nuhman PK — https://huggingface.co/nuhmanpk (CC-BY-SA-4.0). Audio is synthetic.
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
import threading
import time
import wave
from collections import OrderedDict
from pathlib import Path

import numpy as np

from .. import ROOT

log = logging.getLogger("dhana.tts")

VOICES = {"thara": "Thara", "arjun": "Arjun"}
MODEL_DIR = ROOT / "models" / "tts" / "mozhi-tts-v1"
CACHE_DIR = ROOT / "data" / "voice_cache"

_SENT_END = re.compile(r"(?<=[.!?।])\s+")


def split_sentences(text: str, min_len: int = 14) -> list[str]:
    """Split a reply into sentences so the first one can play while the rest are made."""
    parts = [p.strip() for p in _SENT_END.split(text.strip()) if p.strip()]
    out: list[str] = []
    for p in parts:
        if out and len(out[-1]) < min_len:
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    return out or ([text.strip()] if text.strip() else [])


def to_wav(audio: np.ndarray, sr: int) -> bytes:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def cache_key(text: str, voice: str, speed: float) -> str:
    return hashlib.sha1(f"v1|{voice}|{speed:.2f}|{text}".encode("utf-8")).hexdigest()[:24]


class TTSEngine:
    def __init__(self, device: str = "cuda", mem_items: int = 300) -> None:
        self.device = device
        self.tts = None
        self.ready = False
        self.error: str | None = None
        self._lock = threading.Lock()
        self._mem: OrderedDict[str, bytes] = OrderedDict()
        self._mem_items = mem_items
        self._pending: dict[str, tuple[str, str, float]] = {}
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    # ---------- loading ----------
    def load(self) -> None:
        try:
            import mozhi_tts
            import torch

            device = self.device if (self.device != "cuda" or torch.cuda.is_available()) else "cpu"
            src = str(MODEL_DIR) if MODEL_DIR.exists() else "full"
            t0 = time.perf_counter()
            self.tts = mozhi_tts.load(model=src, device=device, backend="torch", manglish=True, progress=False)
            self.tts("നമസ്കാരം.", voice="Thara")  # warm-up (first call compiles kernels)
            self.ready = True
            log.info("Mozhi TTS ready on %s in %.1f s", device, time.perf_counter() - t0)
        except Exception as e:  # keep Dhana usable in text mode
            self.error = f"{type(e).__name__}: {e}"
            log.exception("Mozhi TTS failed to load")

    # ---------- synthesis ----------
    def synth(self, text: str, voice: str = "thara", speed: float = 1.0) -> bytes:
        if not self.ready:
            raise RuntimeError(self.error or "voice is still loading")
        name = VOICES.get(voice.lower(), "Thara")
        with self._lock:  # one synthesis at a time on the GPU
            audio, sr = self.tts(text, voice=name, speed=float(speed))
        return to_wav(np.asarray(audio, dtype=np.float32), int(sr))

    def get(self, key: str) -> bytes | None:
        """Audio for a key: memory -> disk -> synthesize a pending sentence."""
        if key in self._mem:
            self._mem.move_to_end(key)
            return self._mem[key]
        path = CACHE_DIR / f"{key}.wav"
        if path.exists():
            data = path.read_bytes()
        else:
            job = self._pending.get(key)
            if not job:
                return None
            data = self.synth(*job)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
            self._pending.pop(key, None)
        self._mem[key] = data
        if len(self._mem) > self._mem_items:
            self._mem.popitem(last=False)
        return data

    def plan(self, text: str, voice: str = "thara", speed: float = 1.0) -> list[str]:
        """Register the sentences of a reply; returns their audio keys (made when first requested)."""
        voice = voice.lower() if voice.lower() in VOICES else "thara"
        speed = round(min(1.4, max(0.7, float(speed))), 2)
        keys = []
        for s in split_sentences(text):
            k = cache_key(s, voice, speed)
            if k not in self._mem and not (CACHE_DIR / f"{k}.wav").exists():
                self._pending[k] = (s, voice, speed)
                if len(self._pending) > 2000:  # never grows without bound
                    self._pending.pop(next(iter(self._pending)))
            keys.append(k)
        return keys

    def prebuild(self, text: str, voice: str, speed: float = 1.0) -> int:
        """Make and store audio now (used by scripts/build_voice_cache.py)."""
        made = 0
        for k in self.plan(text, voice, speed):
            if not (CACHE_DIR / f"{k}.wav").exists():
                self.get(k)
                made += 1
        return made
