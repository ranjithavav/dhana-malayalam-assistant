"""FastAPI app: chat API, admin API and the browser interface."""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ROOT, auth
from .assistant import Assistant
from .music import Library, music_root
from .nlu.normalize import normalize, strip_name
from .qa import QAError, QAStore, parse as parse_qa, to_text as qa_text
from .skills.editor import EditorError, SkillEditor
from .wakeword.service import FILES as WAKE_FILES, WakeService
from .wakeword.verify import heard_name

log = logging.getLogger("dhana")

WEB = ROOT / "web"
assistant = Assistant()
limiter = auth.LoginLimiter()
editor = SkillEditor(ROOT / "skills")
wake = WakeService(assistant.config)
music_lib = Library(music_root(assistant.config))
qa_store = QAStore(ROOT / "skills" / "qa")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await asyncio.to_thread(assistant.start)
    loader = asyncio.create_task(asyncio.to_thread(assistant.load_models))  # chat works while models load
    yield
    wake.stop()
    assistant.stop()
    loader.cancel()


app = FastAPI(title="Dhana", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
        "style-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; frame-ancestors 'none'"
    )
    path = request.url.path
    if path.startswith("/static/"):  # own files: always check for updates; big libraries/fonts: cache a day
        big = path.startswith(("/static/vendor/", "/static/fonts/"))
        response.headers["Cache-Control"] = "public, max-age=86400" if big else "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if "dhana_uid" not in request.cookies:
        response.set_cookie("dhana_uid", secrets.token_hex(8), max_age=365 * 86400, samesite="lax",
                            secure=request.url.scheme == "https", httponly=True)
    return response


# ---------- pages ----------
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(WEB / "index.html")


@app.get("/admin", include_in_schema=False)
def admin_page():
    return FileResponse(WEB / "admin.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")


# ---------- public API ----------
class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    voice: str = Field(default="", max_length=20)
    speed: float = Field(default=1.0, ge=0.7, le=1.4)
    audio: bool = True


def is_local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def _status(engine) -> str:
    return "ready" if engine.ready else ("error" if engine.error else "loading")


@app.get("/api/info")
def info():
    a, v = assistant.config["assistant"], assistant.config["voice"]
    return {
        "name": a["name"],
        "voice": {"status": _status(assistant.tts), "default": v["default"], "speed": v["speed"],
                  "voices": [{"id": "thara", "name": "Thara (സ്ത്രീ)"}, {"id": "arjun", "name": "Arjun (പുരുഷൻ)"}],
                  "credit": "Mozhi-TTS by Nuhman PK · AI-generated (synthetic) voice"},
        "speech_input": {"status": _status(assistant.asr), "max_seconds": assistant.config["asr"]["max_seconds"]},
        "wakeword": wake.info(),
    }


def _with_audio(reply_dict: dict, voice: str, speed: float, want: bool) -> dict:
    voice = voice or assistant.config["voice"]["default"]
    reply_dict["audio"] = (
        [f"/api/audio/{k}.wav" for k in assistant.tts.plan(reply_dict["text"], voice, speed)]
        if want and assistant.tts.ready and reply_dict["text"] else []
    )
    return reply_dict


@app.post("/api/chat")
async def chat(body: ChatIn, request: Request):
    user = request.cookies.get("dhana_uid", "anon")
    reply = await asyncio.to_thread(assistant.handle, body.text, user, is_local(request))
    return _with_audio(reply.to_dict(), body.voice, body.speed, body.audio)


@app.get("/api/reminders")
def reminders(request: Request, voice: str = "", speed: float = 1.0):
    """Polled by each browser: returns its reminders that are due (each one only once)."""
    user = request.cookies.get("dhana_uid", "anon")
    due = assistant.store.due_reminders(user)
    return [_with_audio({"text": r["text"]}, voice, max(0.7, min(1.4, speed)), True) for r in due]


@app.post("/api/listen")
async def listen(request: Request, voice: str = "", speed: float = 1.0, audio: bool = True):
    """Body: 16 kHz mono 16-bit little-endian PCM from the browser."""
    if not assistant.asr.ready:
        raise HTTPException(503, assistant.asr.error or "speech recognition is still loading")
    max_bytes = int(assistant.config["asr"]["max_seconds"]) * 16000 * 2
    pcm = await request.body()
    if len(pcm) < 3200:
        raise HTTPException(400, "recording too short")
    pcm = pcm[: max_bytes - (max_bytes % 2)]
    if len(pcm) % 2:
        pcm = pcm[:-1]
    t0 = time.perf_counter()
    heard, seconds = await asyncio.to_thread(assistant.asr.transcribe_pcm16, pcm)
    asr_ms = round((time.perf_counter() - t0) * 1000, 1)
    user = request.cookies.get("dhana_uid", "anon")
    if not heard:
        out = {"text": "ഒന്നും കേട്ടില്ല. ഒന്നുകൂടി പറയാമോ?", "skill": None, "score": 0.0, "method": "silence",
               "heard": "", "ms": 0.0, "error": None}
    else:
        out = (await asyncio.to_thread(assistant.handle, heard, user, is_local(request))).to_dict()
    out.update({"transcript": heard, "asr_ms": asr_ms, "audio_seconds": round(seconds, 2)})
    return _with_audio(out, voice, max(0.7, min(1.4, speed)), audio)


@app.get("/api/music/{rel:path}")
async def music_file(rel: str):
    """Songs from the music folder, for the browser's player (supports seeking / Range requests)."""
    path = music_lib.resolve(rel)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


@app.get("/api/audio/{key}.wav")
async def audio_file(key: str):
    if not key.isalnum() or len(key) > 40:
        raise HTTPException(404)
    if not assistant.tts.ready:
        raise HTTPException(503, "voice not ready")
    data = await asyncio.to_thread(assistant.tts.get, key)
    if data is None:
        raise HTTPException(404)
    return Response(data, media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})


# ---------- admin API ----------
def require_admin(request: Request) -> None:
    if not auth.valid_session(request.cookies.get(auth.COOKIE)):
        raise HTTPException(401, "login required")


class LoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@app.get("/api/admin/me")
def admin_me(request: Request):
    return {"configured": auth.is_configured(), "logged_in": auth.valid_session(request.cookies.get(auth.COOKIE))}


@app.post("/api/admin/login")
async def admin_login(body: LoginIn, request: Request, response: Response):
    ip = request.client.host if request.client else "?"
    if not auth.is_configured():
        raise HTTPException(409, "No admin password yet. Run: python scripts/set_admin_password.py")
    wait = limiter.locked(ip)
    if wait:
        raise HTTPException(429, f"Too many attempts. Try again in {int(wait)} s.")
    ok = await asyncio.to_thread(auth.check_password, body.password)
    if not ok:
        limiter.fail(ip)
        await asyncio.sleep(0.5)
        raise HTTPException(401, "Wrong password")
    limiter.ok(ip)
    response.set_cookie(auth.COOKIE, auth.make_session(), max_age=auth.SESSION_SECONDS, httponly=True,
                        samesite="strict", secure=request.url.scheme == "https")
    return {"ok": True}


@app.post("/api/admin/logout")
def admin_logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/admin/skills", dependencies=[Depends(require_admin)])
def admin_skills():
    assistant.registry.refresh(force=True)
    return [
        {"id": s.id, "name": s.name, "kind": s.kind, "enabled": s.enabled, "phrases": s.phrases,
         "responses": s.responses, "error": s.error, "folder": s.dir.name}
        for s in assistant.registry.skills.values() if not s.group
    ]


class TestIn(BaseModel):
    skill_id: str = Field(min_length=1, max_length=100)
    text: str = Field(default="", max_length=500)


@app.post("/api/admin/test", dependencies=[Depends(require_admin)])
async def admin_test(body: TestIn, request: Request):
    reply = await asyncio.to_thread(assistant.test_skill, body.skill_id, body.text, "admin", is_local(request))
    return reply.to_dict()


# ---------- skill editor (admin) ----------
def _edit(fn, *args):
    try:
        result = fn(assistant.registry, *args)
    except EditorError as e:
        raise HTTPException(400, str(e)) from e
    assistant.registry.refresh(force=True)
    return result


class SkillIn(BaseModel):
    name: str = Field(default="", max_length=100)
    enabled: bool = True
    phrases: list[str] = Field(default_factory=list, max_length=300)
    responses: list[str] = Field(default_factory=list, max_length=100)
    code: str = Field(default="", max_length=100_000)
    patterns: list[str] = Field(default_factory=list, max_length=50)


class NewSkillIn(BaseModel):
    id: str = Field(min_length=2, max_length=41)
    name: str = Field(default="", max_length=100)
    kind: str = Field(default="answer", pattern="^(answer|script)$")


class PhraseIn(BaseModel):
    phrase: str = Field(min_length=1, max_length=500)


class EnabledIn(BaseModel):
    enabled: bool


@app.get("/api/admin/skills/{skill_id}", dependencies=[Depends(require_admin)])
def admin_skill_get(skill_id: str):
    assistant.registry.refresh(force=True)
    try:
        data = editor.read(assistant.registry, skill_id)
    except EditorError as e:
        raise HTTPException(404, str(e)) from e
    s = assistant.registry.skills.get(skill_id)
    data["error"] = s.error if s else None
    return data


@app.put("/api/admin/skills/{skill_id}", dependencies=[Depends(require_admin)])
def admin_skill_save(skill_id: str, body: SkillIn):
    _edit(editor.save, skill_id, body.name, body.enabled, body.phrases, body.responses, body.code, body.patterns)
    s = assistant.registry.skills.get(skill_id)
    return {"ok": True, "error": s.error if s else None}


@app.post("/api/admin/skills", dependencies=[Depends(require_admin)])
def admin_skill_create(body: NewSkillIn):
    _edit(editor.create, body.id, body.name, body.kind)
    return {"ok": True, "id": body.id}


@app.post("/api/admin/skills/{skill_id}/enabled", dependencies=[Depends(require_admin)])
def admin_skill_enable(skill_id: str, body: EnabledIn):
    _edit(editor.set_enabled, skill_id, body.enabled)
    return {"ok": True}


@app.post("/api/admin/skills/{skill_id}/phrases", dependencies=[Depends(require_admin)])
def admin_skill_add_phrase(skill_id: str, body: PhraseIn):
    _edit(editor.add_phrase, skill_id, body.phrase)
    return {"ok": True}


@app.delete("/api/admin/skills/{skill_id}", dependencies=[Depends(require_admin)])
def admin_skill_delete(skill_id: str):
    moved_to = _edit(editor.delete, skill_id)
    return {"ok": True, "moved_to": moved_to}


@app.get("/api/admin/unmatched", dependencies=[Depends(require_admin)])
def admin_unmatched():
    return assistant.store.list_unmatched()


@app.delete("/api/admin/unmatched/{item_id}", dependencies=[Depends(require_admin)])
def admin_unmatched_delete(item_id: int):
    assistant.store.delete_unmatched(item_id)
    return {"ok": True}


# ---------- wake word ("Hey Dhana") ----------
# ---------- Q&A import (admin) ----------
class QAText(BaseModel):
    text: str = Field(default="", max_length=2_000_000)
    collection: str = Field(default="", max_length=41)


class QAImport(QAText):
    name: str = Field(default="", max_length=80)
    replace: bool = False


def _qa(fn, *args):
    try:
        result = fn(*args)
    except QAError as e:
        raise HTTPException(400, str(e)) from e
    assistant.registry.refresh(force=True)
    return result


@app.get("/api/admin/qa", dependencies=[Depends(require_admin)])
def qa_list():
    return qa_store.list()


@app.post("/api/admin/qa/preview", dependencies=[Depends(require_admin)])
def qa_preview(body: QAText):
    """Parse pasted text; flag questions another skill or collection already answers."""
    items, problems = parse_qa(body.text)
    flat = [(i, q) for i, it in enumerate(items) for q in it["q"]]
    matches = assistant.matcher.match_many([strip_name(normalize(q)) for _, q in flat])
    for it in items:
        it["clash"] = None
    for (i, q), m in zip(flat, matches):
        sk = assistant.registry.skills.get(m.skill_id) if m.accepted else None
        if items[i]["clash"] is None and sk and (sk.group is None or sk.group != body.collection):
            items[i]["clash"] = {"question": q, "skill": sk.id, "name": sk.name, "score": round(m.score, 2)}
    return {"items": items, "problems": problems}


@app.post("/api/admin/qa/import", dependencies=[Depends(require_admin)])
def qa_import(body: QAImport):
    items, problems = parse_qa(body.text)
    if not items:
        raise HTTPException(400, "ചോദ്യങ്ങൾ ഒന്നും കണ്ടില്ല (no questions found)")
    out = _qa(qa_store.import_items, body.collection or None, body.name, items, body.replace)
    out["problems"] = problems
    return out


@app.get("/api/admin/qa/{cid}", dependencies=[Depends(require_admin)])
def qa_get(cid: str):
    return _qa(qa_store.read, cid)


@app.get("/api/admin/qa/{cid}/export", dependencies=[Depends(require_admin)])
def qa_export(cid: str):
    c = _qa(qa_store.read, cid)
    return Response(qa_text(c["items"]), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{cid}.txt"'})


@app.post("/api/admin/qa/{cid}/enabled", dependencies=[Depends(require_admin)])
def qa_enabled(cid: str, body: EnabledIn):
    _qa(qa_store.set_enabled, cid, body.enabled)
    return {"ok": True}


@app.delete("/api/admin/qa/{cid}/{index}", dependencies=[Depends(require_admin)])
def qa_delete_item(cid: str, index: int):
    _qa(qa_store.delete_item, cid, index)
    return {"ok": True}


@app.delete("/api/admin/qa/{cid}", dependencies=[Depends(require_admin)])
def qa_delete(cid: str):
    _qa(qa_store.delete, cid)
    return {"ok": True}


@app.get("/api/wakeword/files/{name}")
def wakeword_file(name: str):
    path = WAKE_FILES.get(name)
    if path is None or not path.exists() or not wake.enabled:
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "no-cache"})  # revalidated: retraining replaces it


@app.post("/api/wakeword/verify")
async def wake_verify(request: Request):
    """Second wake word check: 16 kHz 16-bit PCM of the last ~1.5 s -> was Dhana's name said?"""
    if not assistant.asr.ready:
        raise HTTPException(503, "speech recognition is still loading")
    pcm = (await request.body())[: 16000 * 2 * 3]
    if len(pcm) < 6400:
        raise HTTPException(400, "too short")
    t0 = time.perf_counter()
    heard = await asyncio.to_thread(assistant.asr.transcribe_short, pcm[: len(pcm) - len(pcm) % 2])
    ok = heard_name(heard)
    log.info("Wake check: %s (heard %r, %.0f ms)", "yes" if ok else "no", heard, (time.perf_counter() - t0) * 1000)
    return {"ok": ok, "heard": heard}


@app.websocket("/api/wakeword/stream")
async def wakeword_stream(ws: WebSocket):
    """Fallback for browsers that cannot run the model: 16 kHz Int16 audio in, scores out."""
    origin, host = ws.headers.get("origin", ""), ws.headers.get("host", "")
    if not origin.endswith("//" + host) or not wake.available():
        await ws.close(code=1008)
        return
    if wake.streams >= wake.max_streams:
        await ws.close(code=1013)
        return
    await ws.accept()
    wake.streams += 1
    try:
        stream = await asyncio.to_thread(wake.new_stream)
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("text") == "reset":
                stream = await asyncio.to_thread(wake.new_stream)
                continue
            data = msg.get("bytes")
            if not data:
                continue
            pcm = np.frombuffer(data[: len(data) // 2 * 2], np.int16)[:16000 * 2]
            stream.model = wake.model()  # picks up a newly trained model
            scores = await asyncio.to_thread(stream.feed, pcm)
            if scores:
                await ws.send_text(json.dumps({"s": [round(x, 4) for x in scores]}))
    except WebSocketDisconnect:
        pass
    finally:
        wake.streams -= 1


@app.get("/api/admin/wakeword", dependencies=[Depends(require_admin)])
def admin_wakeword():
    return {"model": wake.info(), "training": wake.training(),
            "positive": wake.recordings("positive"), "background": wake.recordings("background")}


@app.post("/api/admin/wakeword/train", dependencies=[Depends(require_admin)])
def admin_wakeword_train():
    try:
        wake.start_training()
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    return {"ok": True}


@app.post("/api/admin/wakeword/{kind}", dependencies=[Depends(require_admin)])
async def admin_wakeword_record(kind: str, request: Request):
    if kind not in ("positive", "background"):
        raise HTTPException(404)
    pcm = await request.body()
    if len(pcm) > 16000 * 2 * 125:
        raise HTTPException(413, "recording too long")
    try:
        return await asyncio.to_thread(wake.save, kind, pcm)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/admin/wakeword/{kind}/{name}.wav", dependencies=[Depends(require_admin)])
def admin_wakeword_audio(kind: str, name: str):
    try:
        return FileResponse(wake.path(kind, name), media_type="audio/wav")
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404) from e


@app.delete("/api/admin/wakeword/{kind}/{name}", dependencies=[Depends(require_admin)])
def admin_wakeword_delete(kind: str, name: str):
    try:
        wake.path(kind, name).unlink()
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404) from e
    return {"ok": True}
