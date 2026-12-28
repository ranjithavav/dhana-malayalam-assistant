"""Loads config.yaml on top of built-in defaults."""
from __future__ import annotations

import copy
from typing import Any

import os

import yaml

from . import ROOT

DEFAULTS: dict[str, Any] = {
    "server": {"host": "0.0.0.0", "port": 8443},
    "assistant": {
        "name": "ധന",
        "not_understood": ["ക്ഷമിക്കണം, എനിക്ക് മനസ്സിലായില്ല. ഒന്നുകൂടി പറയാമോ?"],
        "listening": ["പറയൂ, ഞാൻ കേൾക്കുന്നുണ്ട്."],
    },
    "voice": {"default": "thara", "speed": 1.0, "device": "cuda"},
    "asr": {"model": "medium", "device": "cuda", "compute_type": "float16", "beam_size": 1,
            "max_seconds": 20},
    "matching": {"min_confidence": 0.72, "strong_fuzzy": 0.85, "use_embeddings": True,
                 "meaning_min": 0.95, "meaning_gap": 0.02, "agree_min": 0.92, "agree_fuzzy": 0.80},
    "skills": {"timeout_seconds": 5},
    "wakeword": {"enabled": True, "sensitivity": "normal", "max_server_streams": 6},
    "panchangam": {"place": "Thrissur", "lat": 10.5276, "lon": 76.2144},
    "music": {"folder": "music"},
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict[str, Any]:
    path = ROOT / "config.yaml"
    user = {}
    if path.exists():
        user = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cfg = _merge(DEFAULTS, user)
    # quick overrides without editing config.yaml, e.g. DHANA_TTS_DEVICE=cpu (low GPU memory / no GPU)
    if os.environ.get("DHANA_TTS_DEVICE"):
        cfg["voice"]["device"] = os.environ["DHANA_TTS_DEVICE"]
    if os.environ.get("DHANA_ASR_DEVICE"):
        cfg["asr"]["device"] = os.environ["DHANA_ASR_DEVICE"]
    return cfg
