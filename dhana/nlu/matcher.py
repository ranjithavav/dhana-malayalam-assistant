"""Finds the skill for a sentence — and refuses when unsure (Dhana never guesses).

Layers, in order:
  1. pattern   a skill's regex patterns (e.g. "12 times 12")                      -> accept
  2. exact     sentence equals a phrase (also after Manglish -> Malayalam)        -> accept
  3. fuzzy     spelling similarity (rapidfuzz) >= strong_fuzzy                   -> accept
  4. meaning   paraphrase model (multilingual-e5-small) >= meaning_min, clearly
               ahead of the next skill by meaning_gap                            -> accept
  5. agree     fuzzy >= agree_fuzzy AND meaning picks the same skill (at least agree_gap ahead)
               with >= agree_min                                                 -> accept
  otherwise refuse. Without the paraphrase model: fuzzy >= min_confidence is accepted.
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rapidfuzz import fuzz, process

from .. import ROOT
from .normalize import normalize

VEC_CACHE = ROOT / "data" / "cache" / "phrase_vectors.npz"   # meaning vectors of skill phrases, kept across restarts

log = logging.getLogger("dhana.nlu")


@dataclass
class Match:
    skill_id: str | None
    score: float          # 0..1, best evidence for skill_id
    phrase: str | None
    method: str           # pattern | exact | fuzzy | meaning | fuzzy+meaning | none
    accepted: bool = False
    detail: str = ""      # scores, for the admin Test box


def _scorer(query: str, choice: str, **_) -> float:
    # ratio handles spelling mistakes; token_set handles extra words ("ധന, ഇപ്പോൾ സമയം എത്ര").
    # Very short phrases ("hi") only count through token_set when the query is short too.
    r = fuzz.ratio(query, choice)
    ts = fuzz.token_set_ratio(query, choice)
    if len(choice) < 5 and len(query) > 3 * len(choice):
        ts = 0
    return max(r, ts * 0.96)


def _fuzzy_all(query: str, phrases: list[str], lengths: np.ndarray) -> np.ndarray:
    """_scorer against every phrase at once (rapidfuzz in C++, several threads) -> scores 0..100."""
    r = process.cdist([query], phrases, scorer=fuzz.ratio, workers=-1, dtype=np.float32)[0]
    ts = process.cdist([query], phrases, scorer=fuzz.token_set_ratio, workers=-1, dtype=np.float32)[0]
    ts[(lengths < 5) & (len(query) > 3 * lengths)] = 0
    return np.maximum(r, ts * 0.96)


class Matcher:
    def __init__(self, cfg: dict | None = None) -> None:
        m = (cfg or {}).get("matching", {})
        self.min_conf = float(m.get("min_confidence", 0.72))
        self.strong_fuzzy = float(m.get("strong_fuzzy", 0.85))
        self.meaning_min = float(m.get("meaning_min", 0.95))
        self.meaning_gap = float(m.get("meaning_gap", 0.02))
        self.agree_min = float(m.get("agree_min", 0.92))
        self.agree_fuzzy = float(m.get("agree_fuzzy", 0.80))
        self.agree_gap = float(m.get("agree_gap", 0.005))
        self.translit = None
        self.embedder = None
        self._skills: dict = {}
        self._exact: dict[str, str] = {}
        self._phrases: list[str] = []
        self._owners: list[str] = []
        self._patterns: list[tuple[re.Pattern, str]] = []
        self._vecs = None
        self._index = ({}, [], [], [], np.zeros(0, dtype=np.int32), None, np.zeros(0, dtype=np.int64), [])
        self._vec_cache: dict[str, np.ndarray] = {}
        self._lengths = np.zeros(0, dtype=np.int32)
        self._starts = np.zeros(0, dtype=np.int64)     # first phrase of each skill (phrases are grouped by skill)
        self._group_sids: list[str] = []
        self._cache_dirty = False
        self._cache_lock = threading.Lock()
        self._load_vec_cache()

    # ---------- meaning vectors cache on disk ----------
    def _load_vec_cache(self) -> None:
        try:
            if VEC_CACHE.exists():
                with np.load(VEC_CACHE, allow_pickle=False) as d:
                    self._vec_cache = dict(zip(d["keys"].tolist(), d["vecs"]))
        except Exception as e:  # noqa: BLE001 — a broken cache is only rebuilt
            log.warning("Ignoring phrase vector cache: %s", e)
            self._vec_cache = {}

    def _save_vec_cache(self, keep: set[str]) -> None:
        """Atomic write; only phrases still in use are kept, so the file does not grow forever."""
        with self._cache_lock:
            keys = [k for k in self._vec_cache if k in keep]
            if not keys:
                return
            try:
                VEC_CACHE.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=VEC_CACHE.parent, suffix=".npz")
                with os.fdopen(fd, "wb") as f:
                    np.savez(f, keys=np.array(keys), vecs=np.vstack([self._vec_cache[k] for k in keys]).astype(np.float32))
                os.replace(tmp, VEC_CACHE)
            except Exception as e:  # noqa: BLE001
                log.warning("Could not save phrase vector cache: %s", e)

    @classmethod
    def from_config(cls, cfg: dict) -> "Matcher":
        return cls(cfg)

    # ---------- optional helpers (loaded in the background) ----------
    def attach(self, translit=None, embedder=None) -> None:
        if translit is not None:
            self.translit = translit
        if embedder is not None:
            self.embedder = embedder
        self.build(self._skills)

    def _variants(self, text: str) -> list[str]:
        out = [text]
        if self.translit is not None and self.translit.has_latin(text):
            t = normalize(self.translit(text))
            if t and t != text:
                out.append(t)
        return out

    # ---------- index ----------
    def build(self, skills: dict) -> None:
        self._skills = skills
        if self.translit is not None and hasattr(self.translit, "prefetch_many"):
            self.translit.prefetch_many([p for sk in skills.values() if sk.enabled for p in sk.phrases])
        exact, phrases, owners, patterns, seen = {}, [], [], [], set()
        for sid, skill in skills.items():
            if not skill.enabled:
                continue
            for p in skill.phrases:
                for v in self._variants(normalize(p)):
                    if v and (v, sid) not in seen:
                        seen.add((v, sid))
                        exact.setdefault(v, sid)
                        phrases.append(v)
                        owners.append(sid)
            for rx in getattr(skill, "patterns", []) or []:
                try:
                    patterns.append((re.compile(rx, re.IGNORECASE), sid))
                except re.error as e:
                    log.warning("Skill %s: bad pattern %r: %s", sid, rx, e)
        vecs = None
        if self.embedder is not None and phrases:
            missing = [p for p in dict.fromkeys(phrases) if p not in self._vec_cache]
            if missing:
                log.info("Learning the meaning of %d new phrases", len(missing))
                for p, v in zip(missing, self._encode_many(missing)):
                    self._vec_cache[p] = v.astype(np.float32)
                self._cache_dirty = True
            vecs = np.vstack([self._vec_cache[p] for p in phrases])
            if self._cache_dirty:
                self._cache_dirty = False
                threading.Thread(target=self._save_vec_cache, args=(set(phrases),), daemon=True).start()
        starts, group_sids = [], []
        for i, o in enumerate(owners):
            if not group_sids or group_sids[-1] != o:
                starts.append(i)
                group_sids.append(o)
        self._lengths = np.array([len(p) for p in phrases], dtype=np.int32)
        self._starts, self._group_sids = np.array(starts, dtype=np.int64), group_sids
        self._exact, self._phrases, self._owners, self._patterns, self._vecs = exact, phrases, owners, patterns, vecs
        # everything match() needs, swapped in one step so a question answered during a rebuild sees one version
        self._index = (exact, patterns, phrases, owners, self._lengths, vecs, self._starts, self._group_sids)

    # ---------- matching ----------
    def _encode_many(self, texts: list[str]) -> np.ndarray:
        fn = getattr(self.embedder, "encode_many", None)
        return fn(texts) if fn else self.embedder.encode(texts, batch=1)

    def match_many(self, texts: list[str]) -> list[Match]:
        """Same as match() for many sentences, with the meaning model run once for all (bulk import check)."""
        qvecs = {}
        if self.embedder is not None and self._index[5] is not None:
            allv = list(dict.fromkeys(v for t in texts if t for v in self._variants(t)))
            if allv:
                qvecs = dict(zip(allv, self._encode_many(allv)))
        return [self.match(t, qvecs) for t in texts]

    def match(self, text: str, _qvecs: dict | None = None) -> Match:
        if not text:
            return Match(None, 0.0, None, "none")
        exact, patterns, phrases, owners, lengths, vecs, starts, group_sids = self._index
        for rx, sid in patterns:
            if rx.search(text):
                return Match(sid, 1.0, rx.pattern, "pattern", True)
        variants = self._variants(text)
        for v in variants:
            if v in exact:
                return Match(exact[v], 1.0, v, "exact", True)
        if not phrases:
            return Match(None, 0.0, None, "none")

        # fuzzy: best over the original and the transliterated sentence
        f_sid, f_score, f_phrase = None, 0.0, None
        for v in variants:
            sc = _fuzzy_all(v, phrases, lengths)
            i = int(sc.argmax())
            if sc[i] / 100.0 > f_score:
                f_phrase, f_score, f_sid = phrases[i], float(sc[i]) / 100.0, owners[i]
        if f_score >= self.strong_fuzzy:
            return Match(f_sid, f_score, f_phrase, "fuzzy", True, f"fuzzy {f_score:.2f}")
        if vecs is None or self.embedder is None:
            ok = f_score >= self.min_conf
            return Match(f_sid, f_score, f_phrase, "fuzzy" if ok else "none", ok, f"fuzzy {f_score:.2f}")

        # meaning: best phrase similarity per skill
        if _qvecs and all(v in _qvecs for v in variants):
            q = np.vstack([_qvecs[v] for v in variants])
        else:
            q = self.embedder.encode(variants)
        sims = (q @ vecs.T).max(axis=0)
        per = np.maximum.reduceat(sims, starts)          # best phrase per skill
        order = np.argsort(-per)
        g = int(order[0])
        end = int(starts[g + 1]) if g + 1 < len(starts) else len(sims)
        m_sid, m_score = group_sids[g], float(per[g])
        m_idx = int(starts[g]) + int(sims[starts[g]:end].argmax())
        gap = m_score - (float(per[order[1]]) if len(order) > 1 else 0.0)
        detail = f"fuzzy {f_sid} {f_score:.2f} · meaning {m_sid} {m_score:.3f} (gap {gap:.3f})"
        if m_score >= self.meaning_min and gap >= self.meaning_gap:
            return Match(m_sid, m_score, phrases[m_idx], "meaning", True, detail)
        if f_sid == m_sid and f_score >= self.agree_fuzzy and m_score >= self.agree_min and gap >= self.agree_gap:
            return Match(f_sid, max(f_score, m_score), f_phrase, "fuzzy+meaning", True, detail)
        best_sid, best_score = (m_sid, m_score) if m_score >= f_score else (f_sid, f_score)
        return Match(best_sid, best_score, None, "none", False, detail)
