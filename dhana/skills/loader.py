"""Loads skills from the skills/ folder and reloads them when files change."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

_Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # C parser: much faster for big Q&A files


def _yaml(text: str):
    return yaml.load(text, Loader=_Loader)

log = logging.getLogger("dhana.skills")


@dataclass
class Skill:
    id: str
    name: str
    dir: Path
    enabled: bool = True
    phrases: list[str] = field(default_factory=list)
    responses: list[str] = field(default_factory=list)
    handler: Path | None = None
    patterns: list[str] = field(default_factory=list)
    error: str | None = None
    group: str | None = None  # Q&A collection id for imported questions (shown in Admin → Q&A, not in Skills)

    @property
    def kind(self) -> str:
        return "script" if self.handler else "answer"


def _flatten_phrases(raw) -> list[str]:
    if isinstance(raw, dict):
        out = []
        for v in raw.values():
            out.extend(_flatten_phrases(v))
        return out
    if isinstance(raw, list):
        return [str(p).strip() for p in raw if str(p).strip()]
    if isinstance(raw, str) and raw.strip():
        return [raw.strip()]
    return []


def load_skill(folder: Path) -> Skill:
    meta_path = folder / "skill.yaml"
    try:
        meta = _yaml(meta_path.read_text(encoding="utf-8")) or {}
    except Exception as e:  # bad YAML must not break the whole assistant
        return Skill(id=folder.name, name=folder.name, dir=folder, enabled=False, error=f"skill.yaml: {e}")
    handler = None
    if meta.get("handler"):
        handler = (folder / str(meta["handler"])).resolve()
        if folder.resolve() not in handler.parents or not handler.exists():
            return Skill(id=meta.get("id", folder.name), name=meta.get("name", folder.name), dir=folder,
                         enabled=False, error=f"handler not found: {meta['handler']}")
    return Skill(
        id=str(meta.get("id") or folder.name),
        name=str(meta.get("name") or folder.name),
        dir=folder,
        enabled=bool(meta.get("enabled", True)),
        phrases=_flatten_phrases(meta.get("phrases")),
        responses=[str(r) for r in (meta.get("responses") or [])],
        handler=handler,
        patterns=[str(p) for p in (meta.get("patterns") or []) if str(p).strip()],
    )


def load_qa(folder: Path) -> list[Skill]:
    """skills/qa/<id>.yaml -> one answer skill per question (see dhana/qa.py)."""
    from ..qa import ID_RE
    out: list[Skill] = []
    for p in sorted(folder.glob("*.yaml")):
        if not ID_RE.match(p.stem):
            continue
        try:
            data = _yaml(p.read_text(encoding="utf-8")) or {}
        except Exception as e:
            log.warning("Q&A %s: %s", p.name, e)
            continue
        enabled = bool(data.get("enabled", True))
        for n, it in enumerate(data.get("items") or []):
            if not isinstance(it, dict):
                continue
            q = _flatten_phrases(it.get("q"))
            # answers are fixed text: escape { } so they are not read as {placeholders}
            a = [str(x).replace("{", "{{").replace("}", "}}") for x in (it.get("a") or []) if str(x).strip()]
            if q and a:
                out.append(Skill(id=f"qa:{p.stem}:{n}", name=q[0], dir=folder, enabled=enabled, phrases=q,
                                 responses=a, group=p.stem))
    return out


class SkillRegistry:
    """Keeps skills in memory; rescans the folder at most once a second."""

    def __init__(self, root: Path, on_change=None) -> None:
        self.root = root
        self.skills: dict[str, Skill] = {}
        self._sig: tuple = ()
        self._checked = 0.0
        self._lock = threading.Lock()
        self._on_change = on_change

    def _signature(self) -> tuple:
        items = []
        for p in sorted(self.root.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                st = p.stat()
                items.append((str(p), st.st_mtime_ns, st.st_size))
        return tuple(items)

    def refresh(self, force: bool = False) -> bool:
        now = time.monotonic()
        if not force and now - self._checked < 1.0:
            return False
        with self._lock:
            self._checked = now
            sig = self._signature()
            if not force and sig == self._sig:
                return False
            skills: dict[str, Skill] = {}
            for folder in sorted(self.root.iterdir()):
                if folder.is_dir() and (folder / "skill.yaml").exists():
                    s = load_skill(folder)
                    if s.id in skills:
                        s.enabled, s.error = False, f"duplicate id '{s.id}'"
                        s.id = f"{s.id}@{folder.name}"
                    skills[s.id] = s
                    if s.error:
                        log.warning("Skill %s: %s", folder.name, s.error)
            if (self.root / "qa").is_dir():
                for s in load_qa(self.root / "qa"):
                    skills[s.id] = s
            self.skills, self._sig = skills, sig
            log.info("Loaded %d skills", len(skills))
            if self._on_change:
                self._on_change(skills)
            return True
