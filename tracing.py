"""Traces of one chat turn or one knowledge upload: a span per step, with timings, tokens, cost, sources and errors.

Only the admin can read traces (server.py). Before anything is stored or logged, every string is redacted: API keys,
tokens and passwords are removed, and personal data (e-mail addresses, phone and card-like numbers) is masked.
Traces are deleted after RETENTION_DAYS. Prompt fingerprints (a SHA-256 prefix of the system prompt) are stored
alongside the prompts, so two runs can be compared at a glance.
"""

import contextlib
import contextvars
import hashlib
import json
import logging
import re
import threading
import time
import uuid

from auth import _connect

log = logging.getLogger("vst")

RETENTION_DAYS = 30
MAX_TEXT = 60000  # characters kept per prompt or tool input
CLEANUP_EVERY = 3600  # seconds between cleanups

# USD per million tokens (input, output). Estimates from the list prices in use: check them against the provider's
# current price list. A model that is not listed has no cost estimate.
PRICES = {
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "text-embedding-3-small": (0.02, 0.0),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-5-5": (3.00, 15.00),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS traces (
    id              TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    user_id         BIGINT,
    conversation_id TEXT,
    status          TEXT NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL,
    duration_ms     INTEGER NOT NULL,
    input_tokens    INTEGER NOT NULL DEFAULT 0,
    output_tokens   INTEGER NOT NULL DEFAULT 0,
    cost_usd        NUMERIC(12, 6) NOT NULL DEFAULT 0,
    spans           JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS traces_started_idx ON traces (started_at DESC);
"""

# ---- redaction ----

_SECRETS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{10,}"), "[key]"),
    (re.compile(r"sk-(?:proj-)?[A-Za-z0-9_\-]{20,}"), "[key]"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}"), "[token]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[key]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{10,}"), r"\1[token]"),
    (re.compile(r"(?i)\b(password|passwd|secret|api[_\- ]?key|token)(\s*[:=]\s*)\S+"), r"\1\2[redacted]"),
]
_EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
_NUMBER = re.compile(r"(?<!\w)\+?\d[\d \-()]{8,}\d(?!\w)")


def _mask_number(m: re.Match) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    return "[number]" if len(digits) >= 10 else m.group(0)  # phone and card-like numbers; short values stay


def redact(text: str) -> str:
    """Remove secrets and personal data from a string."""
    for pattern, replacement in _SECRETS:
        text = pattern.sub(replacement, text)
    text = _EMAIL.sub("[email]", text)
    return _NUMBER.sub(_mask_number, text)


def _walk(value):
    if isinstance(value, str):
        return redact(value[:MAX_TEXT])
    if isinstance(value, dict):
        return {str(k): _walk(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_walk(v) for v in value]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact(str(value)[:MAX_TEXT])


def fingerprint(text: str) -> str:
    """A short SHA-256 prefix: equal prompts get equal fingerprints, and the text cannot be read back from it."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


def cost_of(model: str, input_tokens: int, output_tokens: int) -> float | None:
    price = PRICES.get(model)
    if not price:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)


# ---- the current trace (one per request or upload; follows the work across threads that copy the context) ----

class Trace:
    def __init__(self, kind: str, user_id=None, conversation_id=None):
        self.id = uuid.uuid4().hex
        self.kind = kind
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.status = "ok"
        self.started = time.time()
        self.spans: list[dict] = []


_current: contextvars.ContextVar = contextvars.ContextVar("trace", default=None)
_cleanup_lock = threading.Lock()
_last_cleanup = 0.0


def start(kind: str, user_id=None, conversation_id=None) -> Trace:
    trace = Trace(kind, user_id, conversation_id)
    _current.set(trace)
    return trace


def current() -> Trace | None:
    return _current.get()


@contextlib.contextmanager
def span(name: str, **attrs):
    """Time one step. Yields a dict: put extra facts (tokens, sources...) into its "attrs" key while the step runs."""
    trace = _current.get()
    record = {"name": name, "attrs": dict(attrs)}
    started = time.time()
    try:
        yield record
    except Exception as exc:
        record["error"] = str(exc)[:500]
        record["error_type"] = type(exc).__name__
        raise
    finally:
        record["ms"] = int((time.time() - started) * 1000)
        if trace is not None:
            trace.spans.append(record)


def event(name: str, **attrs) -> None:
    """A point in time with no duration: used for fallbacks and other decisions."""
    trace = _current.get()
    if trace is not None:
        trace.spans.append({"name": name, "attrs": dict(attrs), "ms": 0, "event": True})


def finish(trace: Trace | None, status: str | None = None) -> None:
    """Store the trace (redacted) and write one JSON log line. Never raises: tracing must not break a request."""
    if trace is None:
        return
    if status:
        trace.status = status
    try:
        spans = _walk(trace.spans)
        input_tokens = output_tokens = 0
        cost = 0.0
        for s in trace.spans:
            a = s.get("attrs", {})
            input_tokens += int(a.get("input_tokens") or 0)
            output_tokens += int(a.get("output_tokens") or 0)
            if a.get("cost_usd") is not None:
                cost += float(a["cost_usd"])
        duration = int((time.time() - trace.started) * 1000)
        log.info("trace %s kind=%s status=%s ms=%d tokens=%d/%d cost=%.6f",
                 trace.id, trace.kind, trace.status, duration, input_tokens, output_tokens, cost)
        with _connect() as conn:
            conn.execute(
                "INSERT INTO traces (id, kind, user_id, conversation_id, status, started_at, duration_ms, "
                "input_tokens, output_tokens, cost_usd, spans) "
                "VALUES (%s, %s, %s, %s, %s, to_timestamp(%s), %s, %s, %s, %s, %s::jsonb)",
                (trace.id, trace.kind, trace.user_id, trace.conversation_id, trace.status, trace.started,
                 duration, input_tokens, output_tokens, round(cost, 6), json.dumps(spans, ensure_ascii=False)),
            )
        cleanup_old()
    except Exception as exc:
        log.warning("could not store trace %s: %r", trace.id, exc)


def cleanup_old(force: bool = False) -> int:
    """Delete traces older than RETENTION_DAYS. Runs at most once an hour unless forced. Returns the count deleted."""
    global _last_cleanup
    with _cleanup_lock:
        if not force and time.time() - _last_cleanup < CLEANUP_EVERY:
            return 0
        _last_cleanup = time.time()
    with _connect() as conn:
        return conn.execute(
            "DELETE FROM traces WHERE started_at < now() - make_interval(days => %s)", (RETENTION_DAYS,)
        ).rowcount


def init_schema() -> None:
    with _connect() as conn:
        conn.execute(SCHEMA)


def list_traces(limit: int = 50, conversation_id: str | None = None) -> list[dict]:
    limit = max(1, min(limit, 200))
    sql = ("SELECT id, kind, user_id, conversation_id, status, started_at, duration_ms, input_tokens, "
           "output_tokens, cost_usd FROM traces")
    params: tuple = ()
    if conversation_id:
        sql += " WHERE conversation_id = %s"
        params = (conversation_id,)
    sql += " ORDER BY started_at DESC LIMIT %s"
    with _connect() as conn:
        rows = conn.execute(sql, (*params, limit)).fetchall()
    return [
        {"id": r[0], "kind": r[1], "user_id": r[2], "conversation_id": r[3], "status": r[4],
         "started_at": r[5].isoformat(), "duration_ms": r[6], "input_tokens": r[7],
         "output_tokens": r[8], "cost_usd": float(r[9])}
        for r in rows
    ]


def get_trace(trace_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, kind, user_id, conversation_id, status, started_at, duration_ms, input_tokens, "
            "output_tokens, cost_usd, spans FROM traces WHERE id = %s",
            (trace_id,),
        ).fetchone()
    if not row:
        return None
    return {"id": row[0], "kind": row[1], "user_id": row[2], "conversation_id": row[3], "status": row[4],
            "started_at": row[5].isoformat(), "duration_ms": row[6], "input_tokens": row[7],
            "output_tokens": row[8], "cost_usd": float(row[9]), "spans": row[10]}


def record(name: str, ms: int, **attrs) -> None:
    """Add a finished step that was timed by the caller (for example a tool call)."""
    trace = _current.get()
    if trace is not None:
        trace.spans.append({"name": name, "attrs": dict(attrs), "ms": int(ms)})
