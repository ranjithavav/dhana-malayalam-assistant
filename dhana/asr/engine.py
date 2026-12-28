"""Malayalam speech recognition: fine-tuned Whisper medium on faster-whisper (CTranslate2) + Silero VAD."""
from __future__ import annotations

import logging
import threading
import time

import numpy as np

from .. import ROOT

log = logging.getLogger("dhana.asr")

MODELS = {
    "medium": ROOT / "models" / "asr" / "ct2-whisper-medium-ml-rmft",
    "large": ROOT / "models" / "asr" / "buzzasr-malayalam-ct2",
}
SAMPLE_RATE = 16000


class ASREngine:
    def __init__(self, model: str = "medium", device: str = "cuda", compute_type: str = "int8_float16",
                 beam_size: int = 2) -> None:
        self.model_name = model
        self.device, self.compute_type, self.beam_size = device, compute_type, beam_size
        self.model = None
        self.ready = False
        self.error: str | None = None
        self._lock = threading.Lock()

    def load(self) -> None:
        try:
            import ctranslate2
            from faster_whisper import WhisperModel

            path = MODELS.get(self.model_name, MODELS["medium"])
            if not (path / "model.bin").exists():
                raise FileNotFoundError(f"speech model not downloaded: {path}")
            device = self.device if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            compute = self.compute_type if device == "cuda" else "int8"
            t0 = time.perf_counter()
            self.model = WhisperModel(str(path), device=device, compute_type=compute)
            self._run(np.zeros(SAMPLE_RATE // 2, dtype=np.float32))  # warm-up
            self.ready = True
            log.info("Speech recognition ready (%s, %s/%s) in %.1f s", path.name, device, compute,
                     time.perf_counter() - t0)
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            log.exception("Speech recognition failed to load")

    def _run(self, audio: np.ndarray) -> str:
        segments, _info = self.model.transcribe(
            audio, language="ml", task="transcribe", beam_size=self.beam_size,
            vad_filter=True, vad_parameters={"min_silence_duration_ms": 400},
            condition_on_previous_text=False, without_timestamps=True,
        )
        return " ".join(s.text.strip() for s in segments).strip()

    def transcribe_short(self, pcm: bytes) -> str:
        """A short clip (wake word check): no silence trimming, greedy, fast."""
        if not self.ready:
            raise RuntimeError(self.error or "speech recognition is still loading")
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        audio = np.concatenate([np.zeros(SAMPLE_RATE // 4, np.float32), audio, np.zeros(SAMPLE_RATE // 4, np.float32)])
        with self._lock:
            segments, _ = self.model.transcribe(audio, language="ml", task="transcribe", beam_size=1,
                                                vad_filter=False, condition_on_previous_text=False,
                                                without_timestamps=True)
            return " ".join(s.text.strip() for s in segments).strip()

    def transcribe_pcm16(self, pcm: bytes) -> tuple[str, float]:
        """16 kHz mono 16-bit PCM -> (text, seconds of audio)."""
        if not self.ready:
            raise RuntimeError(self.error or "speech recognition is still loading")
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        with self._lock:
            text = self._run(audio)
        return text, len(audio) / SAMPLE_RATE
