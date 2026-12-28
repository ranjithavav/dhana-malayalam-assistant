"""Question-and-answer collections: many fixed answers imported at once from pasted text.

Stored as skills/qa/<id>.yaml:
    name: പൊതു ചോദ്യങ്ങൾ
    enabled: true
    items:
      - q: [ഓഫീസ് എപ്പോൾ തുറക്കും, office eppol thurakkum]
        a: [രാവിലെ ഒമ്പത് മണിക്ക് തുറക്കും.]
Every item becomes its own small answer skill ("qa:<id>:<n>"), so the normal matcher (exact, fuzzy, meaning) finds it.

Paste formats understood by parse():
    Q: question            (several Q: lines in a row = other ways to ask the same thing)
    A: answer              (several A: lines = Dhana picks one at random; lines without a prefix continue it)
    ചോദ്യം: … / ഉത്തരം: …   (Malayalam prefixes work too)
    question | answer      (one per line; "q1 ; q2 | answer" for several ways to ask)
    question <TAB> answer  (two columns copied from Excel / Google Sheets)
"""
from __future__ import annotations

import os
import re
import tempfile
import threading
import unicodedata
from pathlib import Path

import yaml

_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_DUMPER = getattr(yaml, "CSafeDumper", yaml.SafeDumper)
ID_RE = re.compile(r"^[a-z0-9_]{1,40}$")
MAX_ITEMS, MAX_Q, MAX_A = 3000, 300, 2000

_Q = re.compile(r"^\s*(?:\d+\s*[.)]\s*)?(?:q|question|ques|ചോ|ചോദ്യം)\s*[:.)\-]\s*(.*)$", re.I)
_A = re.compile(r"^\s*(?:\d+\s*[.)]\s*)?(?:a|ans|answer|ഉ|ഉത്ത|ഉത്തരം)\s*[:.)\-]\s*(.*)$", re.I)


class QAError(ValueError):
    pass


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()


def _key(q: str) -> str:
    return re.sub(r"[\s?.!,।]+", " ", _clean(q).lower()).strip()


def _dedupe(qs: list[str]) -> list[str]:
    seen, out = set(), []
    for q in qs:
        if _key(q) not in seen:
            seen.add(_key(q))
            out.append(q)
    return out


def _variants(q: str) -> list[str]:
    return [v for v in (_clean(x) for x in q.split(";")) if v]


def parse(text: str) -> tuple[list[dict], list[str]]:
    """-> (items [{q: [...], a: [...]}], problems [str]). Same question twice: answers are merged."""
    items: list[dict] = []
    problems: list[str] = []
    cur: dict | None = None
    last = None  # "q" or "a": where a line without a prefix belongs

    def close():
        nonlocal cur
        if cur is not None:
            if cur["q"] and cur["a"]:
                items.append(cur)
            elif cur["q"]:
                problems.append(f"വരി {cur['line']}: ഉത്തരമില്ല — “{cur['q'][0][:60]}”")
            elif cur["a"]:
                problems.append(f"വരി {cur['line']}: ചോദ്യമില്ലാത്ത ഉത്തരം — “{cur['a'][0][:60]}”")
        cur = None

    for n, raw in enumerate(text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        line = raw.strip()
        if not line:
            last = None if last == "q" else last
            continue
        m_q, m_a = _Q.match(line), _A.match(line)
        if m_q:
            if cur is None or cur["a"]:
                close()
                cur = {"q": [], "a": [], "line": n}
            cur["q"] += _variants(m_q.group(1))
            last = "q"
        elif m_a:
            if cur is None:
                cur = {"q": [], "a": [], "line": n}
            if _clean(m_a.group(1)):
                cur["a"].append(_clean(m_a.group(1)))
            last = "a"
        elif "\t" in raw or "|" in line:
            close()
            cells = [c for c in (raw.split("\t") if "\t" in raw else line.split("|", 1))]
            q, answers = _variants(cells[0]), [_clean(c) for c in cells[1:] if _clean(c)]
            if q and answers:
                items.append({"q": q, "a": answers, "line": n})
            else:
                problems.append(f"വരി {n}: ചോദ്യവും ഉത്തരവും രണ്ടും വേണം — “{line[:60]}”")
            last = None
        elif cur is not None and last == "a" and cur["a"]:
            cur["a"][-1] = _clean(cur["a"][-1] + " " + line)  # answer continues on the next line
        elif cur is not None and last == "q" and cur["q"]:
            cur["q"][-1] = _clean(cur["q"][-1] + " " + line)
        else:
            problems.append(f"വരി {n}: മനസ്സിലായില്ല — “{line[:60]}”")
    close()

    items = [it for it in items  # header rows of a copied table
             if not (_key(it["q"][0]) in ("question", "questions", "q", "ചോദ്യം", "ചോദ്യങ്ങൾ")
                     and _key(it["a"][0]) in ("answer", "answers", "a", "ഉത്തരം", "ഉത്തരങ്ങൾ"))]

    merged: dict[str, dict] = {}
    for it in items:
        for v in it["q"] + it["a"]:
            if len(v) > (MAX_A if v in it["a"] else MAX_Q):
                problems.append(f"വരി {it['line']}: വളരെ നീളം കൂടുതൽ — “{v[:40]}…”")
        it["q"] = [v[:MAX_Q] for v in _dedupe(it["q"])]
        it["a"] = [v[:MAX_A] for v in dict.fromkeys(it["a"])]
        k = _key(it["q"][0])
        if k in merged:
            m = merged[k]
            m["q"] = _dedupe(m["q"] + it["q"])
            m["a"] = list(dict.fromkeys(m["a"] + it["a"]))
            problems.append(f"വരി {it['line']}: ഇതേ ചോദ്യം മുമ്പും ഉണ്ട് — ഉത്തരങ്ങൾ ഒന്നിച്ചാക്കി")
        else:
            merged[k] = it
    out = [{"q": it["q"], "a": it["a"]} for it in merged.values()]
    if len(out) > MAX_ITEMS:
        problems.append(f"ഒരു തവണ {MAX_ITEMS} ചോദ്യങ്ങൾ വരെ മാത്രം — ബാക്കി ഒഴിവാക്കി")
        out = out[:MAX_ITEMS]
    return out, problems


def to_text(items: list[dict]) -> str:
    """Back to the Q:/A: text format (for export / editing and importing again)."""
    blocks = []
    for it in items:
        blocks.append("\n".join([f"Q: {q}" for q in it["q"]] + [f"A: {a}" for a in it["a"]]))
    return "\n\n".join(blocks) + "\n"


class QAStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._lock = threading.Lock()

    def path(self, cid: str) -> Path:
        if not ID_RE.match(cid or ""):
            raise QAError("bad collection id")
        return self.folder / f"{cid}.yaml"

    def read(self, cid: str) -> dict:
        p = self.path(cid)
        if not p.exists():
            raise QAError("collection not found")
        data = yaml.load(p.read_text(encoding="utf-8"), Loader=_LOADER) or {}
        return {"id": cid, "name": str(data.get("name") or cid), "enabled": bool(data.get("enabled", True)),
                "items": [{"q": [str(x) for x in (it.get("q") or [])], "a": [str(x) for x in (it.get("a") or [])]}
                          for it in (data.get("items") or []) if isinstance(it, dict)]}

    def _write(self, cid: str, name: str, enabled: bool, items: list[dict]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        text = yaml.dump(Dumper=_DUMPER, data={"name": name, "enabled": enabled, "items": items}, allow_unicode=True,
                              sort_keys=False, width=1000)
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, self.path(cid))

    def list(self) -> list[dict]:
        out = []
        for p in sorted(self.folder.glob("*.yaml")) if self.folder.is_dir() else []:
            if ID_RE.match(p.stem):
                try:
                    c = self.read(p.stem)
                    out.append({"id": c["id"], "name": c["name"], "enabled": c["enabled"], "count": len(c["items"])})
                except Exception as e:  # noqa: BLE001 — a broken file must not hide the others
                    out.append({"id": p.stem, "name": p.stem, "enabled": False, "count": 0, "error": str(e)})
        return out

    def new_id(self, name: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30] or "qa"
        cid, n = base, 2
        while self.path(cid).exists():
            cid, n = f"{base}_{n}", n + 1
        return cid

    def import_items(self, cid: str | None, name: str, items: list[dict], replace: bool) -> dict:
        with self._lock:
            if cid:
                cur = self.read(cid)
                name = name or cur["name"]
                old = [] if replace else cur["items"]
                enabled = cur["enabled"]
            else:
                if not name.strip():
                    raise QAError("collection name needed")
                cid, old, enabled = self.new_id(name), [], True
            by_key = {_key(it["q"][0]): i for i, it in enumerate(old)}
            merged, added, updated = list(old), 0, 0
            for it in items:
                k = _key(it["q"][0])
                if k in by_key:  # same question again: the new answer replaces the old one
                    merged[by_key[k]] = {"q": _dedupe(merged[by_key[k]]["q"] + it["q"]), "a": it["a"]}
                    updated += 1
                else:
                    by_key[k] = len(merged)
                    merged.append({"q": it["q"], "a": it["a"]})
                    added += 1
            self._write(cid, name.strip()[:80], enabled, merged)
            return {"id": cid, "added": added, "updated": updated, "total": len(merged)}

    def delete_item(self, cid: str, index: int) -> None:
        with self._lock:
            c = self.read(cid)
            if not 0 <= index < len(c["items"]):
                raise QAError("no such question")
            del c["items"][index]
            self._write(cid, c["name"], c["enabled"], c["items"])

    def set_enabled(self, cid: str, enabled: bool) -> None:
        with self._lock:
            c = self.read(cid)
            self._write(cid, c["name"], enabled, c["items"])

    def delete(self, cid: str) -> None:
        with self._lock:
            p = self.path(cid)
            if p.exists():
                p.unlink()
