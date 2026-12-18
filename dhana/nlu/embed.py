"""Sentence meaning vectors with multilingual-e5-small (ONNX, int8, CPU) for paraphrase matching."""
from __future__ import annotations

import logging
import threading

import numpy as np

from .. import ROOT

log = logging.getLogger("dhana.nlu")

MODEL_DIR = ROOT / "models" / "nlu" / "multilingual-e5-small" / "onnx"


class Embedder:
    def __init__(self, threads: int = 4) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model = MODEL_DIR / "model_qint8_avx512_vnni.onnx"
        if not model.exists():
            raise FileNotFoundError(f"paraphrase model not downloaded: {model}")
        self.tok = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        self.tok.enable_truncation(64)
        self.tok.enable_padding(pad_id=1, pad_token="<pad>")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}
        self._lock = threading.Lock()
        self._model_path, self._bulk = str(model), None

    def encode_many(self, texts: list[str], workers: int = 6) -> np.ndarray:
        """Many sentences one by one, in parallel (bulk Q&A import). Same vectors as encode(batch=1), ~3x faster."""
        if len(texts) < 24:
            return self.encode(texts, batch=1)
        if self._bulk is None:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            self._bulk = ort.InferenceSession(self._model_path, opts, providers=["CPUExecutionProvider"])
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(workers) as ex:
            return np.vstack(list(ex.map(lambda t: self._one(self._bulk, t), texts)))

    def _one(self, sess, text: str) -> np.ndarray:
        enc = self.tok.encode(f"query: {text}")  # single sentence: no padding
        ids = np.array([enc.ids], dtype=np.int64)
        mask = np.array([enc.attention_mask], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = sess.run(None, feed)[0]
        m = mask[..., None].astype(np.float32)
        v = (hidden * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def encode(self, texts: list[str], batch: int = 32) -> np.ndarray:
        """L2-normalised vectors, one row per text ("query: " prefix as e5 expects for symmetric matching).
        The int8 model gives slightly different vectors depending on what else is in the batch: the matcher
        uses batch=1 everywhere, so a phrase always gets the same vector as when it is asked."""
        out = []
        for i in range(0, len(texts), batch):
            enc = self.tok.encode_batch([f"query: {t}" for t in texts[i:i + batch]])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            with self._lock:
                hidden = self.sess.run(None, feed)[0]  # (batch, seq, 384)
            m = mask[..., None].astype(np.float32)
            v = (hidden * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
            out.append(v / np.linalg.norm(v, axis=1, keepdims=True))
        return np.vstack(out) if out else np.zeros((0, 384), dtype=np.float32)
