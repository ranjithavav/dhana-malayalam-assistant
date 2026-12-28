"""The small wake word classifier. Stored as plain JSON so the browser can run it without extra libraries:
16x96 embeddings -> Linear(1536,H) -> LayerNorm -> ReLU -> Linear(H,H) -> LayerNorm -> ReLU -> Linear(H,1) -> sigmoid
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def _ln(x, g, b, eps=1e-5):
    m = x.mean(-1, keepdims=True)
    v = ((x - m) ** 2).mean(-1, keepdims=True)
    return (x - m) / np.sqrt(v + eps) * g + b


class WakeModel:
    def __init__(self, data: dict) -> None:
        self.meta = data.get("meta", {})
        self.L = [{k: np.asarray(v, np.float32) for k, v in layer.items()} for layer in data["layers"]]

    @classmethod
    def load(cls, path: Path) -> "WakeModel":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def scores(self, x: np.ndarray) -> np.ndarray:
        """x: (n, 16, 96) or (16, 96) -> probabilities (n,)"""
        h = np.asarray(x, np.float32).reshape(-1, 16 * 96)
        l1, l2, l3 = self.L
        h = np.maximum(_ln(h @ l1["w"].T + l1["b"], l1["g"], l1["beta"]), 0)
        h = np.maximum(_ln(h @ l2["w"].T + l2["b"], l2["g"], l2["beta"]), 0)
        z = (h @ l3["w"].T + l3["b"])[:, 0]
        return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))

    def score(self, x: np.ndarray) -> float:
        return float(self.scores(x)[0])
