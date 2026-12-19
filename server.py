"""Web server for the VST3 chat: FastAPI + a static ChatGPT-style page."""

import hmac
import json
import logging
import os
import queue
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field

import auth
import chats
import guardrails
import knowledge
import main
import memory
import rag
import tracing
import resilience
import storage

main.check_env()

# Conversations live in memory, so run a single worker (see Dockerfile).
app_graph = main.build_graph(InMemorySaver())
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()

# A new conversation is only saved once the user sends a first message, so that opening
# or reloading the page does not fill the history with empty conversations.
# thread_id -> (user id, the opening question the assistant showed)
_pending: dict[str, tuple[int, str]] = {}

STATIC = Path(__file__).parent / "static"
SESSION_COOKIE = "session"
MAX_IMAGE_CHARS = 8_000_000  # a data URL of about 6 MB
COOKIE_SECURE = os.getenv("COOKIE_SECURE") == "1"  # set when served over HTTPS


@asynccontextmanager
async def lifespan(_app):
    auth.init_db()
    chats.init_schema()
    knowledge.init_schema()
    memory.init_schema()
    tracing.init_schema()
    tracing.cleanup_old(force=True)
    yield


app = FastAPI(title="VST3 Creator", lifespan=lifespan)


class Credentials(BaseModel):
    username: str
    password: str


# Failed sign-ins per (ip, username): 10 in 15 minutes locks that pair out for the rest of the window.
_failures: dict[tuple[str, str], list[float]] = {}
FAIL_LIMIT, FAIL_WINDOW = 10, 15 * 60


def _recent_failures(key: tuple[str, str]) -> list[float]:
    now = time.time()
    recent = [t for t in _failures.get(key, []) if now - t < FAIL_WINDOW]
    _failures[key] = recent
    return recent


def _start_session(response: Response, user: dict) -> dict:
    token = auth.create_session(user["id"])
    response.set_cookie(
        SESSION_COOKIE, token, max_age=auth.SESSION_DAYS * 86400,
        httponly=True, samesite="lax", secure=COOKIE_SECURE,
    )
    return {"username": user["username"]}


def current_user(request: Request) -> dict:
    user = auth.user_for_session(request.cookies.get(SESSION_COOKIE))
    if not user:
        raise HTTPException(401, "Not signed in")
    return user


@app.post("/api/signup")
def signup(body: Credentials, response: Response):
    try:
        user = auth.create_user(body.username, body.password)
    except auth.AuthError as e:
        raise HTTPException(400, str(e))
    return _start_session(response, user)


@app.post("/api/login")
def login(body: Credentials, request: Request, response: Response):
    key = (request.client.host if request.client else "", body.username.strip().lower())
    if len(_recent_failures(key)) >= FAIL_LIMIT:
        raise HTTPException(429, "Too many failed attempts. Try again later.")
    if knowledge.enabled() and body.username.strip().lower() == knowledge.ADMIN_USERNAME.lower():
        # The admin signs in with ADMIN_USERNAME and ADMIN_PASSWORD. The account is created or updated
        # from those values, and signing in this way also unlocks the knowledge page.
        if hmac.compare_digest(body.password or "", knowledge.ADMIN_PASSWORD):
            user = auth.ensure_account(knowledge.ADMIN_USERNAME, knowledge.ADMIN_PASSWORD)
            _failures.pop(key, None)
            info = _start_session(response, user)
            token = knowledge.unlock_for(user["id"])
            response.set_cookie(
                knowledge.UNLOCK_COOKIE, token, max_age=knowledge.UNLOCK_HOURS * 3600,
                httponly=True, samesite="strict", secure=COOKIE_SECURE,
            )
            return info
    try:
        user = auth.check_login(body.username, body.password)
    except auth.AuthError as e:
        _failures.setdefault(key, []).append(time.time())
        raise HTTPException(401, str(e))
    _failures.pop(key, None)
    return _start_session(response, user)


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.delete_session(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    return {"username": user["username"], "is_admin": knowledge.is_admin(user)}


log = logging.getLogger("vst")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class ChatIn(BaseModel):
    thread_id: str | None = None
    message: str | None = Field(default=None, max_length=guardrails.MAX_TEXT_CHARS)  # None starts a new conversation
    image: str | None = None  # a picture as a data URL (the UI design), optional
    retry: bool = False  # run the step that failed again, with no new message


def _lock_for(thread_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(thread_id, threading.Lock())


def _owns(thread_id: str, user: dict) -> bool:
    pending = _pending.get(thread_id)
    return bool((pending and pending[0] == user["id"]) or chats.owner(thread_id) == user["id"])


def _final_event(thread_id: str, values: dict) -> dict:
    interrupts = values.get("__interrupt__")
    if interrupts:
        return {"thread_id": thread_id, "reply": interrupts[0].value, "done": False}
    return {
        "thread_id": thread_id,
        "reply": values.get("build_message") or "Done.",
        "done": True,
        "description": values.get("description", ""),
        "download_url": f"/api/download/{thread_id}" if values.get("plugin_zip") else "",
        "report": values.get("report"),
    }


@app.post("/api/chat")
def chat(body: ChatIn, user: dict = Depends(current_user)):
    """Streams newline-delimited JSON: {"status": ...} while nodes run, then {"final": ...}."""
    if body.retry:  # run the step that failed again
        thread_id = body.thread_id or ""
        if not _owns(thread_id, user):
            raise HTTPException(404, "Conversation not found")
        config = {"configurable": {"thread_id": thread_id}}
        if not app_graph.get_state(config).next:
            raise HTTPException(409, "Nothing to retry")
        graph_input = None
    elif body.message is None:  # a new conversation, owned by the signed-in user
        thread_id = uuid.uuid4().hex
        _pending[thread_id] = (user["id"], "")
        config = {"configurable": {"thread_id": thread_id}}
        graph_input = {"messages": [], "user_id": user["id"]}  # preferences are kept per user
    else:
        thread_id = body.thread_id or ""
        pending = _pending.get(thread_id)
        if not _owns(thread_id, user):
            raise HTTPException(404, "Conversation not found")
        config = {"configurable": {"thread_id": thread_id}}
        if not body.message.strip() and not body.image:
            raise HTTPException(400, "Empty message")
        if body.image:
            problem = guardrails.check_image(body.image, MAX_IMAGE_CHARS)
            if problem:
                raise HTTPException(400, problem)
        state = app_graph.get_state(config)
        if not state.next:
            raise HTTPException(409, "Conversation not active or already finished")
        asked = state.tasks[0].interrupts[0].value if state.tasks and state.tasks[0].interrupts else ""
        category, refusal = guardrails.check_text(body.message, str(asked))
        if category != "ok":  # nothing is saved and the graph does not move
            blocked = {
                "thread_id": thread_id,
                "reply": refusal,
                "done": False,
                "node": state.next[0],
                "blocked": category,
            }
            trace = tracing.start("chat", user["id"], thread_id)
            tracing.event("guardrail", category=category)
            tracing.finish(trace, "blocked")
            return StreamingResponse(iter([json.dumps({"final": blocked}) + "\n"]), media_type="application/x-ndjson")
        graph_input = Command(resume={"text": body.message, "image": body.image or ""})
        if pending:  # first message: the conversation is saved from here on
            chats.create_conversation(thread_id, user["id"])
            if pending[1]:
                chats.add_message(thread_id, "assistant", pending[1])
            del _pending[thread_id]
        saved = body.message + ("\n" if body.message and body.image else "") + ("[picture attached]" if body.image else "")
        attachment = storage.store_picture(thread_id, body.image) if body.image else None  # kept on S3 when configured
        chats.add_message(thread_id, "user", saved, attachment=attachment)
        chats.set_title_from(thread_id, body.message)

    def events():
        # The turn runs on its own thread, which owns its trace (the stream's own threads do not keep the trace).
        out: queue.Queue = queue.Queue()

        traced = body.message is not None or body.retry  # opening a new chat makes no model call: not traced

        def work():
            trace = tracing.start("chat", user["id"], thread_id) if traced else None
            status = "ok"
            try:
                with _lock_for(thread_id):
                    last = {}
                    try:
                        for mode, chunk in app_graph.stream(graph_input, config, stream_mode=["custom", "values", "tasks"]):
                            if mode == "custom":
                                out.put(json.dumps(chunk) + "\n")
                            elif mode == "tasks":
                                if "input" in chunk:  # a node is starting
                                    out.put(json.dumps({"node": chunk["name"]}) + "\n")
                            else:
                                last = chunk
                        event = _final_event(thread_id, last)
                        waiting = app_graph.get_state(config).next
                        event["node"] = waiting[0] if waiting else "END"
                        if thread_id in _pending:
                            _pending[thread_id] = (user["id"], event["reply"])
                        else:
                            chats.add_message(thread_id, "assistant", event["reply"], bool(event.get("download_url")), event.get("report"))
                            if event.get("download_url"):
                                stored = storage.upload_file(last["plugin_zip"], f"plugins/{thread_id}/vst3.zip", "application/zip")
                                chats.set_plugin(thread_id, stored or last["plugin_zip"])
                        out.put(json.dumps({"final": event}) + "\n")
                    except Exception as e:  # surface failures to the page instead of cutting the stream
                        status = "error"
                        message, retryable = resilience.friendly_error(e)
                        out.put(json.dumps({"error": message, "retryable": retryable}) + "\n")
            finally:
                tracing.finish(trace, status)
                out.put(None)

        threading.Thread(target=work, daemon=True).start()
        while True:
            item = out.get()
            if item is None:
                break
            yield item

    return StreamingResponse(events(), media_type="application/x-ndjson")


@app.get("/api/download/{thread_id}")
def download(thread_id: str, user: dict = Depends(current_user)):
    """Serve the built plugin zip for a finished conversation."""
    plugin_zip = chats.plugin_path(thread_id, user["id"])
    if storage.is_s3_uri(plugin_zip):  # on S3: send the browser to a short-lived link
        try:
            return RedirectResponse(storage.download_url(plugin_zip, "vst3-plugin.zip"), status_code=302)
        except Exception as exc:
            log.error("could not create the download link: %r", exc)
            raise HTTPException(503, "The download is temporarily unavailable. Please try again.")
    if not plugin_zip or not Path(plugin_zip).is_file():
        raise HTTPException(404, "No plugin available for this conversation")
    return FileResponse(plugin_zip, media_type="application/zip", filename="vst3-plugin.zip")


@app.get("/api/conversations")
def conversations(user: dict = Depends(current_user)):
    return chats.list_conversations(user["id"])


@app.get("/api/conversations/{thread_id}")
def conversation(thread_id: str, user: dict = Depends(current_user)):
    conv = chats.get_conversation(thread_id, user["id"])
    if not conv:
        raise HTTPException(404, "Conversation not found")
    # Still resumable only while the graph state is in memory (it is lost on a restart).
    waiting = app_graph.get_state({"configurable": {"thread_id": thread_id}}).next
    conv["active"] = bool(waiting)
    conv["node"] = waiting[0] if waiting else "END"
    return conv


# ---- knowledge base (admin only: the admin account plus the admin password) ----

def knowledge_admin(request: Request, user: dict = Depends(current_user)) -> dict:
    if not knowledge.is_admin(user):
        raise HTTPException(404, "Not found")  # do not reveal that the page exists
    if not knowledge.is_unlocked(request.cookies.get(knowledge.UNLOCK_COOKIE), user["id"]):
        raise HTTPException(403, "Enter the admin password first")
    return user


class Unlock(BaseModel):
    password: str = Field(max_length=256)


class Labels(BaseModel):
    category: str
    tags: list[str] = Field(default_factory=list, max_length=8)


@app.post("/api/knowledge/unlock")
def knowledge_unlock(body: Unlock, response: Response, user: dict = Depends(current_user)):
    if not knowledge.is_admin(user):
        raise HTTPException(404, "Not found")
    if not knowledge.enabled():
        raise HTTPException(503, "The knowledge base is not configured (ADMIN_USERNAME and ADMIN_PASSWORD).")
    try:
        token = knowledge.unlock(user["id"], body.password)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    response.set_cookie(
        knowledge.UNLOCK_COOKIE, token, max_age=knowledge.UNLOCK_HOURS * 3600,
        httponly=True, samesite="strict", secure=COOKIE_SECURE,
    )
    return {"ok": True}


@app.get("/api/knowledge/documents")
def knowledge_list(user: dict = Depends(knowledge_admin)):
    return {"documents": knowledge.list_documents(), "categories": list(knowledge.CATEGORIES)}


@app.post("/api/knowledge/documents")
async def knowledge_upload(file: UploadFile = File(...), user: dict = Depends(knowledge_admin)):
    data = await file.read(knowledge.MAX_UPLOAD_BYTES + 1)
    try:
        doc = knowledge.start_upload(data, file.filename or "", user["id"])
    except knowledge.ProcessingError as e:
        raise HTTPException(400, str(e))
    return doc


@app.get("/api/knowledge/documents/{doc_id}")
def knowledge_get(doc_id: str, user: dict = Depends(knowledge_admin)):
    doc = knowledge.get_document(doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@app.patch("/api/knowledge/documents/{doc_id}/labels")
def knowledge_labels(doc_id: str, body: Labels, user: dict = Depends(knowledge_admin)):
    if body.category not in knowledge.CATEGORIES:
        raise HTTPException(400, "Unknown category.")
    try:
        return knowledge.correct_labels(doc_id, body.category, body.tags)
    except KeyError:
        raise HTTPException(404, "Document not found")
    except knowledge.ProcessingError as e:
        raise HTTPException(400, str(e))


@app.get("/api/knowledge/search")
def knowledge_search(q: str = "", categories: str = "", tags: str = "",
                     user: dict = Depends(knowledge_admin)):
    """Search the index with the same label filters the code writer uses. Empty filters mean no filter."""
    query = q.strip()
    if not query or len(query) > 500:
        raise HTTPException(400, "Enter a search text.")
    cats = {c.strip() for c in categories.split(",") if c.strip()} or None
    if cats and not cats <= set(knowledge.CATEGORIES):
        raise HTTPException(400, "Unknown category.")
    wanted = [t.strip() for t in tags.split(",") if t.strip()] or None
    text, sources = rag.search([query], per_query=6, max_chars=6000, categories=cats, tags=wanted)
    return {"text": text, "sources": sources}


# ---- traces (admin only: the same protection as the knowledge page) ----

@app.get("/api/traces")
def traces_list(conversation: str = "", limit: int = 50, user: dict = Depends(knowledge_admin)):
    return {"traces": tracing.list_traces(limit, conversation or None)}


@app.get("/api/traces/{trace_id}")
def trace_get(trace_id: str, user: dict = Depends(knowledge_admin)):
    trace = tracing.get_trace(trace_id)
    if not trace:
        raise HTTPException(404, "Trace not found")
    return trace


class Archive(BaseModel):
    archived: bool


@app.post("/api/knowledge/documents/{doc_id}/archive")
def knowledge_archive(doc_id: str, body: Archive, user: dict = Depends(knowledge_admin)):
    try:
        return knowledge.archive_document(doc_id, body.archived)
    except KeyError:
        raise HTTPException(404, "Document not found")
    except knowledge.ProcessingError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/knowledge/documents/{doc_id}")
def knowledge_delete(doc_id: str, user: dict = Depends(knowledge_admin)):
    try:
        knowledge.delete_document(doc_id)
    except KeyError:
        raise HTTPException(404, "Document not found")
    except knowledge.ProcessingError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.get("/knowledge")
def knowledge_page():
    return FileResponse(STATIC / "knowledge.html")


# ---- preferences the assistant stored (each user sees and changes only their own) ----

class PreferenceUpdate(BaseModel):
    value: str = Field(max_length=memory.MAX_VALUE + 1)


@app.get("/api/memory")
def memory_list(user: dict = Depends(current_user)):
    return {"items": memory.list_prefs(user["id"])}


@app.patch("/api/memory/{pref_id}")
def memory_update(pref_id: int, body: PreferenceUpdate, user: dict = Depends(current_user)):
    try:
        item = memory.update(user["id"], pref_id, body.value)
    except memory.PreferenceError as e:
        raise HTTPException(400, str(e))
    if not item:
        raise HTTPException(404, "Preference not found")
    return item


@app.delete("/api/memory/{pref_id}")
def memory_delete(pref_id: int, user: dict = Depends(current_user)):
    if not memory.delete(user["id"], pref_id):
        raise HTTPException(404, "Preference not found")
    return {"ok": True}


@app.post("/api/memory/clear")
def memory_clear(user: dict = Depends(current_user)):
    return {"deleted": memory.clear(user["id"])}


@app.get("/healthz")
def healthz():
    return {"ok": True}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
