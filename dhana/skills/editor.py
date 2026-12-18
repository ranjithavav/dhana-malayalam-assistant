"""Create / read / save / delete skills on disk for the browser editor (admin only)."""
from __future__ import annotations

import ast
import re
import shutil
import time
from pathlib import Path

import yaml

ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")

TEMPLATE_CODE = '''"""{name} — Dhana skill.

ctx.text      what the user said (cleaned up)
ctx.raw_text  exactly what was heard / typed
ctx.slots     {{"numbers": [...]}}  numbers found in the sentence (words or digits)
ctx.user      browser id (use it for per-person data)
ctx.local     True when the request came from this PC itself
ctx.store     saved data for this skill: ctx.store.get(key, default), ctx.store.set(key, value)

Return a dict: its keys fill {{placeholders}} in the responses,
or {{"say": "full reply"}} to skip the responses.
"""
from dhana.speak import date_ml, duration_ml, money_ml, number_ml, time_ml


def run(ctx):
    return {{"say": "ഇത് പുതിയ സ്കിൽ ആണ്."}}
'''


class EditorError(ValueError):
    pass


def _clean_lines(items) -> list[str]:
    out, seen = [], set()
    for x in items or []:
        x = str(x).strip()
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def check_code(code: str) -> None:
    try:
        tree = ast.parse(code, filename="handler.py")
    except SyntaxError as e:
        raise EditorError(f"Python error on line {e.lineno}: {e.msg}") from e
    if not any(isinstance(n, ast.FunctionDef) and n.name == "run" for n in tree.body):
        raise EditorError("handler.py needs a function:  def run(ctx):")


def _write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


class SkillEditor:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.trash = root / ".trash"

    def folder(self, registry, skill_id: str) -> Path:
        s = registry.skills.get(skill_id)
        if s:
            return s.dir
        if ID_RE.match(skill_id) and (self.root / skill_id / "skill.yaml").exists():
            return self.root / skill_id
        raise EditorError(f"skill '{skill_id}' not found")

    def read(self, registry, skill_id: str) -> dict:
        d = self.folder(registry, skill_id)
        meta = yaml.safe_load((d / "skill.yaml").read_text(encoding="utf-8")) or {}
        handler = d / str(meta.get("handler") or "handler.py")
        phrases = meta.get("phrases") or []
        if isinstance(phrases, dict):
            phrases = [p for v in phrases.values() for p in (v or [])]
        return {
            "id": str(meta.get("id") or d.name), "name": str(meta.get("name") or d.name),
            "enabled": bool(meta.get("enabled", True)), "phrases": [str(p) for p in phrases],
            "responses": [str(r) for r in (meta.get("responses") or [])],
            "patterns": [str(p) for p in (meta.get("patterns") or [])],
            "code": handler.read_text(encoding="utf-8") if meta.get("handler") and handler.exists() else "",
        }

    def save(self, registry, skill_id: str, name: str, enabled: bool, phrases, responses, code: str,
             patterns=None) -> None:
        d = self.folder(registry, skill_id)
        phrases, responses = _clean_lines(phrases), _clean_lines(responses)
        old = yaml.safe_load((d / "skill.yaml").read_text(encoding="utf-8")) or {}
        patterns = _clean_lines(old.get("patterns") if patterns is None else patterns)
        for rx in patterns:
            try:
                re.compile(rx)
            except re.error as e:
                raise EditorError(f"Pattern '{rx}' is not a valid regular expression: {e}") from e
        code = (code or "").replace("\r\n", "\n")
        has_code = bool(code.strip())
        if not phrases:
            raise EditorError("Add at least one phrase (what people say to use this skill).")
        if not responses and not has_code:
            raise EditorError("Add at least one response, or Python code that returns {\"say\": ...}.")
        if has_code:
            check_code(code)
        meta = {"id": skill_id, "name": (name or skill_id).strip(), "enabled": bool(enabled)}
        if has_code:
            meta["handler"] = "handler.py"
        if patterns:
            meta["patterns"] = patterns
        meta["phrases"] = phrases
        meta["responses"] = responses
        for k, v in old.items():  # keep any other settings written by hand
            if k not in meta and k not in ("handler", "patterns"):
                meta[k] = v
        if has_code:
            _write(d / "handler.py", code if code.endswith("\n") else code + "\n")
        elif (d / "handler.py").exists():
            (d / "handler.py").replace(d / "handler.py.bak")  # keep the old code, just in case
        _write(d / "skill.yaml", yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000))

    def create(self, registry, skill_id: str, name: str, kind: str) -> None:  # noqa: ARG002
        if not ID_RE.match(skill_id or ""):
            raise EditorError("ID must be 2–41 characters: small English letters, digits and _ , starting with a letter.")
        d = self.root / skill_id
        if d.exists():
            raise EditorError(f"A skill folder '{skill_id}' already exists.")
        d.mkdir(parents=True)
        name = (name or skill_id).strip()
        meta = {"id": skill_id, "name": name, "enabled": False}
        if kind == "script":
            meta["handler"] = "handler.py"
            _write(d / "handler.py", TEMPLATE_CODE.format(name=name))
        meta["phrases"] = [name]
        meta["responses"] = [] if kind == "script" else ["ഇതാണ് മറുപടി."]
        _write(d / "skill.yaml", yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000))

    def set_enabled(self, registry, skill_id: str, enabled: bool) -> None:
        d = self.folder(registry, skill_id)
        meta = yaml.safe_load((d / "skill.yaml").read_text(encoding="utf-8")) or {}
        meta["enabled"] = bool(enabled)
        _write(d / "skill.yaml", yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000))

    def add_phrase(self, registry, skill_id: str, phrase: str) -> None:
        phrase = (phrase or "").strip()
        if not phrase:
            raise EditorError("empty phrase")
        data = self.read(registry, skill_id)
        if phrase not in data["phrases"]:
            data["phrases"].append(phrase)
        self.save(registry, skill_id, data["name"], data["enabled"], data["phrases"], data["responses"], data["code"],
                  data["patterns"])

    def delete(self, registry, skill_id: str) -> str:
        """Moves the skill folder to skills/.trash (not permanently deleted)."""
        d = self.folder(registry, skill_id)
        self.trash.mkdir(exist_ok=True)
        dest = self.trash / f"{d.name}-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.move(str(d), str(dest))
        return str(dest.relative_to(self.root.parent))
