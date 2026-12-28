"""Manglish (Malayalam in English letters) -> Malayalam script, using Mozhi's transliterator
(word list + small character model + rules, offline, CPU). New words are batched into one model call."""
from __future__ import annotations

import logging
import re
import threading

from .. import ROOT

log = logging.getLogger("dhana.nlu")
_LATIN = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"[A-Za-z][A-Za-z']*")


class Transliterator:
    def __init__(self) -> None:
        from mozhi_tts import manglish as mg

        self._mg = mg
        self.xl = mg.Manglish(str(ROOT / "models" / "tts" / "mozhi-tts-v1"))
        self._lock = threading.Lock()

    @staticmethod
    def has_latin(text: str) -> bool:
        return bool(_LATIN.search(text))

    def _prefetch(self, text: str) -> None:
        """Run all not-yet-known words through the model in one batch."""
        xl, mg = self.xl, self._mg
        new = sorted({w.lower().replace("'", "") for w in _WORD.findall(text)}
                     - set(xl.cache) - set(mg.LEXICON))
        new = [w for w in new if not (w.isupper() and len(w) <= 6)]
        if not new or xl.nn is None:
            return
        for w, r in zip(new, xl.nn(new)):
            xl.cache[w] = r if mg._is_malayalam(r) else mg.rule_translit(w)

    def prefetch_many(self, texts: list[str], batch: int = 256) -> None:
        """Learn all new words of many sentences in a few big batches (fast bulk import)."""
        xl, mg = self.xl, self._mg
        if xl.nn is None:
            return
        with self._lock:
            words = set()
            for t in texts:
                if self.has_latin(t):
                    words |= {w.lower().replace("'", "") for w in _WORD.findall(t.lower())}
            new = sorted(words - set(xl.cache) - set(mg.LEXICON))
            new = [w for w in new if not (w.isupper() and len(w) <= 6)]
            for i in range(0, len(new), batch):
                part = new[i:i + batch]
                try:
                    for w, r in zip(part, xl.nn(part)):
                        xl.cache[w] = r if mg._is_malayalam(r) else mg.rule_translit(w)
                except Exception as e:  # noqa: BLE001
                    log.warning("Transliteration batch failed: %s", e)

    def __call__(self, text: str) -> str:
        if not self.has_latin(text):
            return text
        with self._lock:
            try:
                self._prefetch(text.lower())
                return self.xl(text.lower())
            except Exception as e:  # never let transliteration break a request
                log.warning("transliteration failed for %r: %s", text, e)
                return text
