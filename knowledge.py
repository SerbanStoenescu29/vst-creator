"""Knowledge documents: upload a PDF or DOCX, extract it to Markdown, label it, chunk it, embed it and add it to the index.

Each upload becomes a row in the `documents` table with a status that the admin page polls:
queued -> extracting -> labeling -> embedding -> indexed, or failed with an error message.
Files are kept under OUTPUT_DIR/knowledge/<id>/ and, when S3 is on, under knowledge/docs/<id>/ on S3:
original.<ext>, document.md and metadata.json. Only the admin account can use this (see server.py).
"""

import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

import rag
import resilience
import storage
import tracing
from auth import _connect

log = logging.getLogger("vst")

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
UNLOCK_HOURS = 8
UNLOCK_COOKIE = "knowledge_unlock"
KNOWLEDGE_DIR = Path(os.getenv("OUTPUT_DIR", "output")) / "knowledge"
KNOWLEDGE_MODEL = os.getenv("KNOWLEDGE_MODEL", "gpt-4.1-mini")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PAGES = 300
CHUNK_CHARS = 1800
CHUNK_OVERLAP = 200
REQUIRED_JUCE_VERSION = "8.0.8"
CATEGORIES = ("JUCE API", "DSP theory", "UI design", "music theory", "audio engineering theory")
STATUSES = ("queued", "extracting", "labeling", "embedding", "indexed", "failed")
TYPES = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id                TEXT PRIMARY KEY,
    source            TEXT NOT NULL,
    title             TEXT NOT NULL DEFAULT '',
    category          TEXT,
    tags              TEXT[] NOT NULL DEFAULT '{}',
    version           INTEGER NOT NULL DEFAULT 1,
    status            TEXT NOT NULL,
    error             TEXT,
    content_hash      TEXT,
    juce_version      TEXT,
    chunk_count       INTEGER NOT NULL DEFAULT 0,
    labels_corrected  BOOLEAN NOT NULL DEFAULT false,
    uploaded_by       BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS documents_source_idx ON documents (source);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS archived BOOLEAN NOT NULL DEFAULT false;
"""


class ProcessingError(Exception):
    """A problem with the document itself, shown to the admin as the failure reason."""


# ---- metadata (validated before anything is indexed) ----

class DocMeta(BaseModel):
    document_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    title: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=200)
    category: Literal["JUCE API", "DSP theory", "UI design", "music theory", "audio engineering theory"]
    tags: list[str] = Field(default_factory=list, max_length=8)
    version: int = Field(ge=1)
    status: Literal["queued", "extracting", "labeling", "embedding", "indexed", "failed"]
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    juce_version: str | None = None

    @field_validator("tags")
    @classmethod
    def _tags(cls, tags: list[str]) -> list[str]:
        out = []
        for t in tags:
            t = " ".join(str(t).split()).lower()[:40]
            if t and t not in out:
                out.append(t)
        return out

    @model_validator(mode="after")
    def _juce_version(self):
        # JUCE API documentation is only accepted for the one JUCE version the plugin code is written for.
        if self.category == "JUCE API" and self.juce_version != REQUIRED_JUCE_VERSION:
            found = self.juce_version or "unknown"
            raise ValueError(f"JUCE API documents must be for JUCE {REQUIRED_JUCE_VERSION} (this one is {found}).")
        return self


# ---- extraction ----

def extract_markdown(path: Path, ext: str) -> str:
    if ext == "pdf":
        return _pdf_to_markdown(path)
    if ext == "docx":
        return _docx_to_markdown(path)
    raise ProcessingError("Only PDF and DOCX files are supported.")


def _pdf_to_markdown(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if len(reader.pages) > MAX_PAGES:
        raise ProcessingError(f"The PDF has {len(reader.pages)} pages; the limit is {MAX_PAGES}.")
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    text = "\n\n".join(p for p in pages if p)
    if not text:
        raise ProcessingError("No text found in the PDF. Scanned pages need OCR, which this app does not do.")
    return text


def _docx_to_markdown(path: Path) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    lines = []
    for child in doc.element.body.iterchildren():  # keep paragraphs and tables in document order
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name or "") if para.style is not None else ""
            level = re.search(r"(\d+)$", style)
            if style.startswith("Heading") and level:
                lines.append("#" * min(int(level.group(1)), 6) + " " + text)
            else:
                lines.append(text)
        elif tag == "tbl":
            table = Table(child, doc)
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                lines.append("| " + " | ".join(cells) + " |")
    text = "\n\n".join(lines)
    if not text.strip():
        raise ProcessingError("No text found in the DOCX.")
    return text


def sniff(data: bytes, ext: str) -> bool:
    """The file's first bytes must match its type (the same kind of check as for pictures)."""
    if ext == "pdf":
        return data[:5] == b"%PDF-"
    if ext == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                return "word/document.xml" in z.namelist()
        except zipfile.BadZipFile:
            return False
    return False


# ---- labels ----

LABEL_PROMPT = """Classify this document for a knowledge base used to write audio plugins (JUCE, C++).
Answer only with a JSON object:
{{"relevant": true only if the text is about audio plugins, JUCE, DSP, UI design, music theory or audio engineering;
false for anything else (for example tickets, invoices, letters, personal or unrelated documents),
"category": one of {categories}, "tags": up to 5 short lowercase tags, "juce_version": the JUCE version the text
documents (for example "8.0.8") or null if the text does not say}}
Use "JUCE API" only for documentation of the JUCE library itself.

Title: {title}
Text (start):
{text}"""

_JUCE_VERSION = re.compile(r"JUCE[\s_-]*v?(\d+\.\d+\.\d+)", re.I)


def label_document(markdown: str, title: str) -> dict:
    prompt = LABEL_PROMPT.format(categories=" / ".join(f'"{c}"' for c in CATEGORIES), title=title, text=markdown[:6000])
    with tracing.span("model_call", label="Document labels", model=KNOWLEDGE_MODEL,
                      prompt_fingerprint=tracing.fingerprint(LABEL_PROMPT), prompt=prompt) as s:
        response = resilience.post(
            os.getenv("OPENAI_CHAT_URL", "https://api.openai.com/v1/chat/completions"),
            headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
            json={
                "model": KNOWLEDGE_MODEL,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=120,
        )
        used = response.json().get("usage") or {}
        n_in, n_out = int(used.get("prompt_tokens", 0)), int(used.get("completion_tokens", 0))
        s["attrs"].update(input_tokens=n_in, output_tokens=n_out, cost_usd=tracing.cost_of(KNOWLEDGE_MODEL, n_in, n_out),
                           response=response.json()["choices"][0]["message"]["content"])
    answer = json.loads(response.json()["choices"][0]["message"]["content"])
    juce_version = answer.get("juce_version")
    if not juce_version:  # the text may name the version even when the model did not report it
        found = _JUCE_VERSION.search(markdown)
        juce_version = found.group(1) if found else None
    if answer.get("relevant") is False or answer.get("category") not in CATEGORIES:
        raise ProcessingError(
            "Rejected: this document is not about audio plugins, JUCE, DSP, UI design, or music or audio theory."
        )
    return {
        "category": answer.get("category"),
        "tags": answer.get("tags") or [],
        "juce_version": juce_version,
    }


# ---- chunking ----

def chunk_markdown(markdown: str) -> list[str]:
    """Split at headings first, then by size with some overlap so that no chunk is too long for the index."""
    sections, current = [], []
    for line in markdown.splitlines():
        if line.startswith("#") and current:
            sections.append("\n".join(current).strip())
            current = []
        current.append(line)
    if current:
        sections.append("\n".join(current).strip())
    chunks = []
    for section in filter(None, sections):
        start = 0
        while start < len(section):
            piece = section[start : start + CHUNK_CHARS]
            if piece.strip():
                chunks.append(piece)
            if start + CHUNK_CHARS >= len(section):
                break
            start += CHUNK_CHARS - CHUNK_OVERLAP
    return chunks


# ---- database ----

def init_schema() -> None:
    with _connect() as conn:
        conn.execute(SCHEMA)


def _row(row) -> dict:
    keys = ("id", "source", "title", "category", "tags", "version", "status", "error", "content_hash",
            "juce_version", "chunk_count", "labels_corrected", "archived", "created_at", "updated_at")
    out = dict(zip(keys, row))
    out["created_at"] = out["created_at"].isoformat()
    out["updated_at"] = out["updated_at"].isoformat()
    return out


_COLUMNS = ("id, source, title, category, tags, version, status, error, content_hash, juce_version, "
            "chunk_count, labels_corrected, archived, created_at, updated_at")


def list_documents() -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(f"SELECT {_COLUMNS} FROM documents ORDER BY created_at DESC").fetchall()
    return [_row(r) for r in rows]


def get_document(doc_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(f"SELECT {_COLUMNS} FROM documents WHERE id = %s", (doc_id,)).fetchone()
    return _row(row) if row else None


def find_by_hash(content_hash: str, exclude_id: str = "") -> dict | None:
    with _connect() as conn:
        row = conn.execute(f"SELECT {_COLUMNS} FROM documents WHERE content_hash = %s AND id <> %s AND status = 'indexed'",
                           (content_hash, exclude_id)).fetchone()
    return _row(row) if row else None


def find_by_source(source: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(f"SELECT {_COLUMNS} FROM documents WHERE source = %s", (source,)).fetchone()
    return _row(row) if row else None


def _set(doc_id: str, **fields) -> None:
    names = ", ".join(f"{k} = %s" for k in fields)
    with _connect() as conn:
        conn.execute(
            f"UPDATE documents SET {names}, updated_at = now() WHERE id = %s",
            (*fields.values(), doc_id),
        )


# ---- files ----

def _write_metadata(doc: dict, meta: dict) -> None:
    KNOWLEDGE_DIR.joinpath(doc["id"]).mkdir(parents=True, exist_ok=True)
    text = json.dumps(meta, indent=2, ensure_ascii=False)
    (KNOWLEDGE_DIR / doc["id"] / "metadata.json").write_text(text, encoding="utf-8")
    storage.put_bytes(text.encode("utf-8"), f"knowledge/docs/{doc['id']}/metadata.json", "application/json")


def _meta_dict(doc_id: str, source: str, title: str, label: dict, version: int, content_hash: str, status: str) -> dict:
    return {
        "document_id": doc_id,
        "title": title,
        "source": source,
        "category": label["category"],
        "tags": label["tags"],
        "version": version,
        "status": status,
        "content_hash": content_hash,
        "juce_version": label["juce_version"],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


# ---- the pipeline ----

def process(doc_id: str, path: Path, ext: str, source: str, user_id: int | None) -> None:
    """Run in a background thread. Every failure ends with status 'failed' and the reason."""
    trace = tracing.start("knowledge", user_id, doc_id)
    status = "ok"
    try:
        _process(doc_id, path, ext, source)
    except ProcessingError as exc:
        status = "failed"
        tracing.event("rejected", reason=str(exc))
        _set(doc_id, status="failed", error=str(exc))
    except ValidationError as exc:
        status = "failed"
        _set(doc_id, status="failed", error=exc.errors()[0]["msg"].removeprefix("Value error, "))
    except Exception as exc:  # unexpected: keep the detail in the log, show a short reason
        status = "error"
        log.exception("processing %s failed", doc_id)
        _set(doc_id, status="failed", error="Unexpected error while processing. Check the server log.")
    finally:
        tracing.finish(trace, status)


def _embedding_input(header: str, chunk: str) -> str:
    """The exact text that is embedded. Labels are not part of it, so a label change never needs a new embedding."""
    return header + chunk


def _process(doc_id: str, path: Path, ext: str, source: str) -> None:
    doc = get_document(doc_id)
    title = Path(source).stem[:200] or "Untitled"
    _set(doc_id, status="extracting", error=None)
    markdown = extract_markdown(path, ext)
    content_hash = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
    if doc["content_hash"] == content_hash:  # the hash is stored only after a successful index: same file, nothing to do
        _set(doc_id, status="indexed")
        return
    other = find_by_hash(content_hash, exclude_id=doc_id)
    if other:  # the same content under another name: reject instead of storing a second copy
        raise ProcessingError(f"Rejected: this content is already in the knowledge base as '{other['source']}'.")
    _set(doc_id, status="labeling")
    label = label_document(markdown, title)
    version = doc["version"] if doc["content_hash"] is None else doc["version"] + 1
    meta = _meta_dict(doc_id, source, title, label, version, content_hash, "labeling")
    DocMeta(**meta)  # raises ValidationError with a clear message
    _set(doc_id, status="embedding", category=label["category"], tags=label["tags"], juce_version=label["juce_version"])

    chunks = chunk_markdown(markdown)
    if not chunks:
        raise ProcessingError("The document has no text to index.")
    header = f"[{source.replace(']', ')')}] {title}\n"
    texts = [_embedding_input(header, c) for c in chunks]
    hashes = [hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts]
    known = rag.reusable_vectors(doc_id)  # vectors of the previous version, by embedding-input hash
    missing = [i for i, h in enumerate(hashes) if h not in known]
    with tracing.span("embedding", chunks=len(texts), reused=len(texts) - len(missing), embedded=len(missing),
                      model=rag.EMBED_MODEL):
        fresh = {}
        for start_i in range(0, len(missing), 100):
            batch = missing[start_i : start_i + 100]
            for i, vec in zip(batch, rag.embed([texts[i] for i in batch])):
                fresh[i] = vec
    vectors = np.vstack([fresh[i] if i in fresh else known[h] for i, h in enumerate(hashes)])
    labels = [{"category": label["category"], "tags": label["tags"], "doc_id": doc_id, "hash": h,
               "archived": bool(doc.get("archived"))} for h in hashes]
    rag.update_index(doc_id, texts, vectors, labels)  # replaces every chunk of the previous version

    final = _meta_dict(doc_id, source, title, label, version, content_hash, "indexed")
    DocMeta(**final)
    folder = KNOWLEDGE_DIR / doc_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "document.md").write_text(markdown, encoding="utf-8")
    storage.put_bytes(markdown.encode("utf-8"), f"knowledge/docs/{doc_id}/document.md", "text/markdown")
    _write_metadata(doc, final)
    _set(doc_id, status="indexed", error=None, version=version, content_hash=content_hash, chunk_count=len(texts))
    if storage.enabled():  # keep the index copy on S3 in step with the local one
        for name in ("chunks.json", "labels.json", "vectors.npy"):
            storage.upload_file(rag.INDEX_DIR / name, f"knowledge/index/{name}")


def archive_document(doc_id: str, archived: bool) -> dict:
    """Hide a document from retrieval (archived) or show it again. Its chunks and files are kept."""
    doc = get_document(doc_id)
    if not doc:
        raise KeyError(doc_id)
    if doc["status"] != "indexed":
        raise ProcessingError("Only indexed documents can be archived or restored.")
    rag.set_archived(doc_id, archived)
    _set(doc_id, archived=archived)
    _write_metadata(doc, {"document_id": doc_id, "archived": archived, "status": "indexed"})
    if storage.enabled():
        storage.upload_file(rag.INDEX_DIR / "labels.json", "knowledge/index/labels.json")
    return get_document(doc_id)


def delete_document(doc_id: str) -> None:
    """Remove a document for good: its chunks, its row, and its files (local and S3)."""
    doc = get_document(doc_id)
    if not doc:
        raise KeyError(doc_id)
    if doc["status"] in ("queued", "extracting", "labeling", "embedding"):
        raise ProcessingError("A document that is still being processed cannot be deleted yet.")
    rag.update_index(doc_id, [], None, [])
    with _connect() as conn:
        conn.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
    shutil.rmtree(KNOWLEDGE_DIR / doc_id, ignore_errors=True)
    storage.delete_prefix(f"knowledge/docs/{doc_id}/")
    if storage.enabled():
        storage.upload_file(rag.INDEX_DIR / "labels.json", "knowledge/index/labels.json")
        storage.upload_file(rag.INDEX_DIR / "chunks.json", "knowledge/index/chunks.json")
        storage.upload_file(rag.INDEX_DIR / "vectors.npy", "knowledge/index/vectors.npy")


def start_upload(data: bytes, filename: str, user_id: int) -> dict:
    """Store an upload and start processing it in the background. Returns the document row."""
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext not in TYPES:
        raise ProcessingError("Only PDF and DOCX files are supported.")
    if not data:
        raise ProcessingError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ProcessingError("The file is larger than 20 MB.")
    if not sniff(data, ext):
        raise ProcessingError(f"The file does not look like a real {ext.upper()} file.")
    source = Path(filename).name[:200]
    existing = find_by_source(source)
    if existing and existing["status"] in ("queued", "extracting", "labeling", "embedding"):
        raise ProcessingError("A document with this file name is still being processed.")
    doc_id = existing["id"] if existing else uuid.uuid4().hex
    folder = KNOWLEDGE_DIR / doc_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"original.{ext}"
    path.write_bytes(data)
    storage.upload_file(path, f"knowledge/docs/{doc_id}/original.{ext}", TYPES[ext])
    with _connect() as conn:
        if existing:
            conn.execute(
                "UPDATE documents SET status = 'queued', error = NULL, updated_at = now() WHERE id = %s", (doc_id,)
            )
        else:
            conn.execute(
                "INSERT INTO documents (id, source, title, status, uploaded_by) VALUES (%s, %s, %s, 'queued', %s)",
                (doc_id, source, Path(source).stem[:200], user_id),
            )
    threading.Thread(target=process, args=(doc_id, path, ext, source, user_id), daemon=True).start()
    return get_document(doc_id)


def correct_labels(doc_id: str, category: str, tags: list[str]) -> dict:
    """Change a document's category and tags. Only its metadata is rewritten: nothing is re-embedded."""
    doc = get_document(doc_id)
    if not doc:
        raise KeyError(doc_id)
    if doc["status"] != "indexed":
        raise ProcessingError("Labels can be changed once the document is indexed.")
    label = {"category": category, "tags": tags, "juce_version": doc["juce_version"]}
    meta = _meta_dict(doc_id, doc["source"], doc["title"], label, doc["version"], doc["content_hash"], "indexed")
    try:
        DocMeta(**meta)
    except ValidationError as exc:
        raise ProcessingError(exc.errors()[0]["msg"].removeprefix("Value error, "))
    clean = DocMeta(**meta).tags  # normalised tags
    rag.set_labels(doc_id, category, clean)
    _set(doc_id, category=category, tags=clean, labels_corrected=True)
    _write_metadata(doc, {**meta, "tags": clean, "labels_corrected": True})
    if storage.enabled():
        storage.upload_file(rag.INDEX_DIR / "labels.json", "knowledge/index/labels.json")
    return get_document(doc_id)


# ---- admin access: the admin account plus the admin password, unlocked for a few hours ----

_unlocked: dict[str, tuple[int, float]] = {}  # token -> (user id, expiry)
_bad_tries: dict[int, list[float]] = {}  # user id -> failed attempts (kept in memory)


def enabled() -> bool:
    return bool(ADMIN_USERNAME and ADMIN_PASSWORD)


def is_admin(user: dict) -> bool:
    return enabled() and user["username"].lower() == ADMIN_USERNAME.lower()


def unlock_for(user_id: int) -> str:
    """A new unlock token for this user (the caller has already checked the admin password)."""
    token = secrets.token_urlsafe(32)
    _unlocked[token] = (user_id, time.time() + UNLOCK_HOURS * 3600)
    return token


def unlock(user_id: int, password: str) -> str:
    recent = [t for t in _bad_tries.get(user_id, []) if time.time() - t < 900]
    _bad_tries[user_id] = recent
    if len(recent) >= 5:
        raise PermissionError("Too many wrong passwords. Try again in 15 minutes.")
    if not hmac.compare_digest(password or "", ADMIN_PASSWORD):
        recent.append(time.time())
        raise PermissionError("Wrong admin password.")
    _bad_tries.pop(user_id, None)
    token = secrets.token_urlsafe(32)
    _unlocked[token] = (user_id, time.time() + UNLOCK_HOURS * 3600)
    return token


def is_unlocked(token: str | None, user_id: int) -> bool:
    entry = _unlocked.get(token or "")
    if not entry or entry[1] < time.time():
        _unlocked.pop(token or "", None)
        return False
    return entry[0] == user_id
