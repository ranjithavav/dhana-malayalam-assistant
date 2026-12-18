"""Runs skill handlers in a separate process with a timeout.

A crash or endless loop in a skill only kills the worker; it is restarted on the next call.
"""
from __future__ import annotations

import importlib.util
import multiprocessing as mp
import threading
import traceback
from types import SimpleNamespace


class SkillStore:
    """ctx.store — small persistent key-value storage for one skill (values must be JSON-compatible)."""

    def __init__(self, db, skill_id: str) -> None:
        self._db, self._skill = db, skill_id

    def get(self, key: str, default=None):
        import json
        row = self._db.execute("SELECT value FROM kv WHERE skill=? AND key=?", (self._skill, str(key))).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key: str, value) -> None:
        import json
        self._db.execute("INSERT OR REPLACE INTO kv (skill, key, value) VALUES (?,?,?)",
                         (self._skill, str(key), json.dumps(value, ensure_ascii=False)))
        self._db.commit()

    def delete(self, key: str) -> None:
        self._db.execute("DELETE FROM kv WHERE skill=? AND key=?", (self._skill, str(key)))
        self._db.commit()

    def keys(self) -> list[str]:
        return [r[0] for r in self._db.execute("SELECT key FROM kv WHERE skill=?", (self._skill,))]


def _worker_loop(conn) -> None:
    cache: dict[str, tuple[int, object]] = {}
    import os
    import sqlite3
    db = None
    while True:
        try:
            msg = conn.recv()
        except EOFError:
            return
        path, ctx = msg
        try:
            db_path = ctx.pop("_db", None)
            if db_path and db is None:
                db = sqlite3.connect(db_path, timeout=5)
                db.execute("CREATE TABLE IF NOT EXISTS kv (skill TEXT, key TEXT, value TEXT, PRIMARY KEY (skill, key))")
            if db is not None:
                ctx["store"] = SkillStore(db, ctx.get("skill_id", "?"))
            mtime = os.stat(path).st_mtime_ns
            cached = cache.get(path)
            if not cached or cached[0] != mtime:
                spec = importlib.util.spec_from_file_location(f"skill_{abs(hash(path))}_{mtime}", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                cache[path] = (mtime, module)
            module = cache[path][1]
            if not hasattr(module, "run"):
                raise AttributeError("handler.py has no run(ctx) function")
            result = module.run(SimpleNamespace(**ctx))
            if result is None:
                result = {}
            if isinstance(result, str):
                result = {"say": result}
            if not isinstance(result, dict):
                raise TypeError(f"run(ctx) must return a dict or str, got {type(result).__name__}")
            import json
            safe = json.loads(json.dumps({str(k): v for k, v in result.items()}, ensure_ascii=False, default=str))
            conn.send(("ok", safe))
        except Exception:
            conn.send(("error", traceback.format_exc(limit=6)))


class SkillError(Exception):
    pass


class SkillRunner:
    def __init__(self, timeout: float = 5.0) -> None:
        self.timeout = timeout
        self._lock = threading.Lock()
        self._proc = None
        self._conn = None

    def _start(self) -> None:
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        proc = ctx.Process(target=_worker_loop, args=(child,), daemon=True, name="dhana-skill-worker")
        proc.start()
        self._proc, self._conn = proc, parent

    def _kill(self) -> None:
        if self._proc is not None:
            self._proc.kill()
            self._proc.join(timeout=2)
        self._proc = self._conn = None

    def start(self) -> None:
        with self._lock:
            if self._proc is None or not self._proc.is_alive():
                self._start()

    def run(self, handler_path: str, ctx: dict) -> dict:
        with self._lock:
            if self._proc is None or not self._proc.is_alive():
                self._start()
            try:
                self._conn.send((handler_path, ctx))
                if not self._conn.poll(self.timeout):
                    self._kill()
                    raise SkillError(f"skill took longer than {self.timeout:g} s and was stopped")
                status, payload = self._conn.recv()
            except (EOFError, BrokenPipeError, OSError) as e:
                self._kill()
                raise SkillError(f"skill worker crashed: {e}") from e
        if status != "ok":
            raise SkillError(payload)
        return payload

    def close(self) -> None:
        with self._lock:
            self._kill()
