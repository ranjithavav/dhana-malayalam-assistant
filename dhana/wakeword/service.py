"""Wake word on the server: model files for browsers, the streaming fallback, recordings and (re)training."""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np

from .. import ROOT
from . import CLASSIFIER, DATA_DIR, MODEL_DIR

log = logging.getLogger("dhana.wakeword")

FILES = {"melspectrogram.onnx": MODEL_DIR / "melspectrogram.onnx",
         "embedding_model.onnx": MODEL_DIR / "embedding_model.onnx",
         "hey_dhana.json": CLASSIFIER}
KINDS = {"positive": (0.5, 4.0), "background": (3.0, 120.0)}   # allowed recording length in seconds
NAME_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
STATUS = DATA_DIR / "status.json"


def _other_run_active() -> bool:
    """A training run reports progress at least every ~30 s; a fresh 'running' status means one is going."""
    try:
        st = json.loads(STATUS.read_text(encoding="utf-8"))
    except Exception:
        return False
    return st.get("state") == "running" and time.time() - float(st.get("updated", 0)) < 120


class WakeService:
    def __init__(self, cfg: dict) -> None:
        w = cfg.get("wakeword", {})
        self.enabled = bool(w.get("enabled", True))
        self.sensitivity = str(w.get("sensitivity", "normal"))
        self.max_streams = int(w.get("max_server_streams", 6))
        self.streams = 0
        self._feats = None
        self._model = None
        self._mtime = 0.0
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None

    # ---------- model ----------
    def available(self) -> bool:
        return self.enabled and all(p.exists() for p in FILES.values())

    def model(self):
        """The classifier, reloaded when a new training run replaces the file."""
        if not CLASSIFIER.exists():
            return None
        m = CLASSIFIER.stat().st_mtime
        if self._model is None or m != self._mtime:
            with self._lock:
                if self._model is None or m != self._mtime:
                    from .model import WakeModel
                    self._model, self._mtime = WakeModel.load(CLASSIFIER), m
                    log.info("Wake word model loaded (%s)", self._model.meta.get("created"))
        return self._model

    def info(self) -> dict:
        if not self.available():
            return {"available": False}
        meta = self.model().meta
        from .verify import CANDIDATE
        return {"available": True, "sensitivity": self.sensitivity, "thresholds": meta.get("thresholds", {}),
                "candidate": CANDIDATE, "created": meta.get("created"), "version": int(self._mtime)}

    def new_stream(self):
        from .features import Features, Stream
        if self._feats is None:
            with self._lock:
                if self._feats is None:
                    self._feats = Features(threads=1)
        return Stream(self._feats, self.model())

    # ---------- recordings ----------
    def folder(self, kind: str) -> Path:
        if kind not in KINDS:
            raise ValueError("unknown kind")
        return DATA_DIR / kind

    def recordings(self, kind: str) -> list[dict]:
        d = self.folder(kind)
        out = []
        for p in sorted(d.glob("*.wav")) if d.exists() else []:
            out.append({"name": p.stem, "seconds": round((p.stat().st_size - 44) / 32000, 1)})
        return out

    def save(self, kind: str, pcm: bytes) -> dict:
        lo, hi = KINDS[kind]
        a = np.frombuffer(pcm[: len(pcm) // 2 * 2], np.int16)
        sec = len(a) / 16000
        if not lo <= sec <= hi:
            raise ValueError(f"recording must be {lo:g}–{hi:g} seconds (got {sec:.1f})")
        peak = int(np.abs(a).max()) if len(a) else 0
        if kind == "positive" and peak < 800:
            raise ValueError("too quiet — speak a little louder or closer to the microphone")
        if peak >= 32760 and (np.abs(a) >= 32760).mean() > 0.002:
            raise ValueError("too loud (clipped) — move a little away from the microphone")
        from .train import write_wav
        d = self.folder(kind)
        d.mkdir(parents=True, exist_ok=True)
        name = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        write_wav(d / f"{name}.wav", a.astype(np.float32))
        return {"name": name, "seconds": round(sec, 1)}

    def path(self, kind: str, name: str) -> Path:
        if not NAME_RE.match(name):
            raise ValueError("bad name")
        p = self.folder(kind) / f"{name}.wav"
        if not p.exists():
            raise FileNotFoundError(name)
        return p

    # ---------- training (separate process; the server stays responsive) ----------
    def training(self) -> dict:
        st = {}
        if STATUS.exists():
            try:
                st = json.loads(STATUS.read_text(encoding="utf-8"))
            except Exception:
                st = {}
        running = (self._proc is not None and self._proc.poll() is None) or _other_run_active()
        if st.get("state") == "running" and not running:
            st["state"] = "stopped"
            st["message"] = "Training stopped unexpectedly — see logs/wakeword_train.log"
        st["running"] = running
        return st

    def start_training(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            raise RuntimeError("training is already running")
        if _other_run_active():
            raise RuntimeError("training is already running (started from the command line)")
        logs = ROOT / "logs"
        logs.mkdir(exist_ok=True)
        out = open(logs / "wakeword_train.log", "w", encoding="utf-8")
        env = dict(os.environ, HF_HUB_OFFLINE="1", PYTHONIOENCODING="utf-8")
        # lower priority, so Dhana stays quick while it trains
        extra = ({"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt"
                 else {"preexec_fn": lambda: os.nice(10)})
        self._proc = subprocess.Popen([sys.executable, "-m", "dhana.wakeword.train"], cwd=str(ROOT), env=env,
                                      stdout=out, stderr=subprocess.STDOUT, **extra)
        out.close()
        log.info("Wake word training started (pid %s)", self._proc.pid)

    def stop(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
