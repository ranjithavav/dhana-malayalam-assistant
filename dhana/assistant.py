"""The request pipeline: clean text -> match skill -> answer or run script -> reply text."""
from __future__ import annotations

import logging
import random
import time
from dataclasses import asdict, dataclass

from . import ROOT
from .config import load_config
from .db import Store
from .nlu.matcher import Matcher
from .nlu.normalize import normalize, strip_name
from .nlu.numbers import find_numbers
from .skills.loader import SkillRegistry
from .skills.worker import SkillError, SkillRunner

log = logging.getLogger("dhana")


class _Keep(dict):
    """Leaves unknown {placeholders} visible instead of crashing."""

    def __missing__(self, key):
        return "{" + key + "}"


@dataclass
class Reply:
    text: str
    skill: str | None
    score: float
    method: str
    heard: str
    ms: float
    error: str | None = None
    detail: str = ""
    action: dict | None = None  # for the browser, e.g. {"type": "music", "action": "play", "tracks": [...]}

    def to_dict(self) -> dict:
        return asdict(self)


def render(templates: list[str], data: dict) -> str:
    if "say" in data and data["say"]:
        return str(data["say"])
    if not templates:
        return ""
    return random.choice(templates).format_map(_Keep(data))


class Assistant:
    def __init__(self) -> None:
        self.config = load_config()
        self.matcher = Matcher(self.config)
        self.registry = SkillRegistry(ROOT / "skills", on_change=self.matcher.build)
        self.runner = SkillRunner(timeout=float(self.config["skills"]["timeout_seconds"]))
        self.store = Store(ROOT / "data" / "dhana.db")
        from .asr.engine import ASREngine
        from .tts.engine import TTSEngine

        v, s = self.config["voice"], self.config["asr"]
        self.tts = TTSEngine(device=v["device"])
        self.asr = ASREngine(model=s["model"], device=s["device"], compute_type=s["compute_type"],
                             beam_size=int(s["beam_size"]))

    def load_models(self) -> None:
        """Slow: loads speech models onto the GPU. Runs in the background after the server is up."""
        import threading
        t = threading.Thread(target=self.tts.load, name="tts-load", daemon=True)
        t.start()
        self.load_language_models()
        self.asr.load()
        t.join()

    def load_language_models(self) -> None:
        """Manglish transliteration + paraphrase matching (CPU). Matching works without them meanwhile."""
        from .nlu.translit import Transliterator
        translit = embedder = None
        try:
            translit = Transliterator()
        except Exception as e:
            log.warning("Manglish transliteration not available: %s", e)
        if self.config["matching"].get("use_embeddings", True):
            try:
                from .nlu.embed import Embedder
                embedder = Embedder()
            except Exception as e:
                log.warning("Paraphrase matching not available: %s", e)
        self.matcher.attach(translit, embedder)
        log.info("Matching ready: transliteration=%s, paraphrase=%s", translit is not None, embedder is not None)

    def start(self) -> None:
        self.registry.refresh(force=True)
        self.runner.start()
        try:
            self.runner.run(str(ROOT / "dhana" / "skills" / "_warmup.py"), {})
        except SkillError as e:
            log.warning("Skill worker warm-up failed: %s", e)

    def stop(self) -> None:
        self.runner.close()

    def _run_skill(self, skill, text: str, raw: str, user: str, local: bool) -> dict:
        """Runs a script skill; handles special result keys. Raises SkillError."""
        if not skill.handler:
            return {}
        ctx = {"text": text, "raw_text": raw, "user": user, "local": local, "skill_id": skill.id,
               "slots": {"numbers": find_numbers(text)}, "now": time.time(),
               "_db": str(ROOT / "data" / "dhana.db")}
        data = self.runner.run(str(skill.handler), ctx)
        remind = data.pop("_remind", None)
        if isinstance(remind, dict) and remind.get("in_seconds"):
            secs = max(1.0, min(7 * 86400.0, float(remind["in_seconds"])))
            self.store.add_reminder(user, time.time() + secs, str(remind.get("text") or "ഓർമ്മപ്പെടുത്തൽ: സമയമായി."))
        music = data.pop("_music", None)
        if isinstance(music, dict) and music.get("action"):
            data["_action"] = {"type": "music", **music}
        return data

    def handle(self, raw: str, user: str = "anon", local: bool = False) -> Reply:
        t0 = time.perf_counter()
        self.registry.refresh()
        text = strip_name(normalize(raw))
        a = self.config["assistant"]

        def done(reply: str, skill=None, score=0.0, method="none", error=None, action=None) -> Reply:
            return Reply(reply, skill, round(score, 3), method, text, round((time.perf_counter() - t0) * 1000, 1), error,
                         action=action)

        if not text:
            return done(random.choice(a["listening"]), method="name-only")

        m = self.matcher.match(text)
        if not m.accepted:
            self.store.log_unmatched(raw, m.skill_id, m.score)
            return done(random.choice(a["not_understood"]), score=m.score)

        skill = self.registry.skills[m.skill_id]
        try:
            data = self._run_skill(skill, text, raw, user, local)
        except SkillError as e:
            log.error("Skill %s failed: %s", skill.id, e)
            return done("ക്ഷമിക്കണം, ആ ജോലി ചെയ്യുന്നതിനിടെ ഒരു പ്രശ്നം ഉണ്ടായി.", skill.id, m.score, m.method, str(e))
        action = data.pop("_action", None)
        return done(render(skill.responses, data), skill.id, m.score, m.method, action=action)

    def test_skill(self, skill_id: str, raw: str, user: str = "admin", local: bool = False) -> Reply:
        """Run one specific skill regardless of matching (for the admin Test button)."""
        t0 = time.perf_counter()
        self.registry.refresh(force=True)
        skill = self.registry.skills.get(skill_id)
        text = strip_name(normalize(raw))
        if not skill:
            return Reply("", None, 0, "none", text, 0, f"skill '{skill_id}' not found")
        data, err = {}, skill.error
        if not err:
            try:
                data = self._run_skill(skill, text, raw, user, local)
                data.pop("_action", None)
            except SkillError as e:
                err = str(e)
        m = self.matcher.match(text)
        r = Reply(render(skill.responses, data) if not err else "", skill.id,
                  round(m.score, 3) if (m.skill_id == skill.id and m.accepted) else 0.0, m.method, text,
                  round((time.perf_counter() - t0) * 1000, 1), err)
        r.detail = f"{m.detail} → {'accepted: ' + str(m.skill_id) if m.accepted else 'refused'}"
        return r
