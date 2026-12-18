"""Speech features for the wake word: Google speech_embedding via openWakeWord's ONNX models (CPU)."""
from __future__ import annotations

import numpy as np

from . import CHUNK, MODEL_DIR, WINDOW


_rng = np.random.default_rng()


def dither(audio: np.ndarray) -> np.ndarray:
    """Add +-1 step of noise. Exact digital silence makes chunked and whole-clip spectrograms disagree;
    real microphones never give exact zeros, so this costs nothing and keeps training == live."""
    a = np.asarray(audio, np.float32)
    return a + _rng.integers(-1, 2, len(a)).astype(np.float32)


class Features:
    def __init__(self, threads: int = 2) -> None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        prov = ["CPUExecutionProvider"]
        self.mel = ort.InferenceSession(str(MODEL_DIR / "melspectrogram.onnx"), opts, providers=prov)
        self.emb = ort.InferenceSession(str(MODEL_DIR / "embedding_model.onnx"), opts, providers=prov)

    def melspec(self, audio: np.ndarray) -> np.ndarray:
        """int16 (or int16-scaled float) audio -> (frames, 32)."""
        x = np.asarray(audio, dtype=np.float32)[None, :]
        spec = self.mel.run(None, {"input": x})[0]
        return np.squeeze(spec, axis=(0, 1)) / 10.0 + 2.0

    def embed_windows(self, windows: np.ndarray, batch: int = 256) -> np.ndarray:
        """(n, 76, 32) mel windows -> (n, 96)."""
        out = []
        for i in range(0, len(windows), batch):
            x = windows[i:i + batch, :, :, None].astype(np.float32)
            out.append(self.emb.run(None, {"input_1": x})[0].reshape(len(x), 96))
        return np.vstack(out) if out else np.zeros((0, 96), np.float32)

    def embeddings(self, audio: np.ndarray, add_dither: bool = True) -> np.ndarray:
        """Whole clip -> (n, 96), computed exactly like Stream does live (the spectrogram model's silence floor
        depends on what it is given, so training features must be made from the same 110 ms pieces).
        Embedding m is made after 1280*(m+11) samples and covers audio up to sample 1280*m + 13840."""
        a = dither(audio) if add_dither else np.asarray(audio, np.float32)
        k = np.arange(1, len(a) // CHUNK)
        if len(k) < 9:
            return np.zeros((0, 96), np.float32)
        # one piece per call: the model's silence floor is computed over everything in one call (even a batch)
        frames = np.concatenate([self.melspec(a[CHUNK * i - 480:CHUNK * i + CHUNK]) for i in k])
        starts = np.arange(8 * 9 - 76 + 8, len(frames) - 76 + 1, 8)
        return self.embed_windows(np.stack([frames[s:s + 76] for s in starts]))


class Stream:
    """Streaming detector state for one microphone (used by the server-side fallback)."""

    def __init__(self, feats: Features, model) -> None:
        self.f, self.model = feats, model
        self.raw = np.zeros(0, np.float32)
        self.pending = np.zeros(0, np.int16)
        self.mel = np.ones((76, 32), np.float32)
        self.emb = np.zeros((0, 96), np.float32)

    def feed(self, pcm: np.ndarray, add_dither: bool = True) -> list[float]:
        """Add int16 audio; returns one score per new 80 ms step."""
        self.pending = np.concatenate([self.pending, pcm.astype(np.int16)])
        scores = []
        while len(self.pending) >= CHUNK:
            chunk, self.pending = self.pending[:CHUNK], self.pending[CHUNK:]
            self.raw = np.concatenate([self.raw, dither(chunk) if add_dither else chunk.astype(np.float32)])[-(CHUNK + 480):]
            if len(self.raw) < CHUNK + 480:
                continue
            self.mel = np.vstack([self.mel, self.f.melspec(self.raw)])[-76:]
            e = self.f.embed_windows(self.mel[None])
            self.emb = np.vstack([self.emb, e])[-WINDOW:]
            scores.append(self.model.score(self.emb) if len(self.emb) == WINDOW else 0.0)
        return scores
