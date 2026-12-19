"""Small RAG over the JUCE headers and the uploaded knowledge documents.

Build the JUCE index once (needs OPENAI_API_KEY, costs a few cents):

    python build_rag_index.py

The index is three files in INDEX_DIR: chunks.json (text), vectors.npy (embeddings) and labels.json
(one {"category", "tags", "doc_id"} per chunk). Documents are added by knowledge.py through update_index().
"""

import json
import logging
import os
import re
import shutil
import threading
from pathlib import Path

import resilience
import storage
import numpy as np

log = logging.getLogger("vst")

RAG_DIR = Path(os.getenv("RAG_DIR", Path(__file__).parent / "rag_data"))
SOURCE_DIR = RAG_DIR / "juce_modules"
BUNDLED_INDEX_DIR = RAG_DIR / "index"  # read-only copy shipped in the image
INDEX_DIR = Path(os.getenv("RAG_INDEX_DIR", BUNDLED_INDEX_DIR))  # writable where updates go (see docker-compose.yml)
EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-3-small")
EMBED_DIMS = 512
MAX_CHUNK_CHARS = 2000
JUCE_CATEGORY = "JUCE API"

_DOC = re.compile(r"/\*\*.*?\*/", re.S)
_index = None  # (chunks, vectors, labels), loaded on first use
_lock = threading.Lock()  # one writer at a time; readers take the loaded tuple, which is never changed in place


def _clean(text: str) -> str:
    lines = [re.sub(r"^\s*\*+/?\s?", "", ln).rstrip() for ln in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def chunk_header(rel: str, text: str) -> list[str]:
    """One chunk per doxygen comment block, followed by the declaration it documents."""
    chunks = []
    for m in _DOC.finditer(text):
        doc = _clean(m.group(0).removeprefix("/**").removesuffix("*/"))
        if len(doc) < 60:
            continue
        decl = []
        for line in text[m.end():].lstrip("\r\n").splitlines()[:6]:
            decl.append(line.rstrip())
            if "{" in line or ";" in line:
                break
        chunk = f"[{rel}]\n{doc}\n{chr(10).join(decl)}".strip()
        chunks.append(chunk[:MAX_CHUNK_CHARS])
    return chunks


def embed(texts: list[str]) -> np.ndarray:
    response = resilience.post(
        "https://api.openai.com/v1/embeddings",
        headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
        json={"model": EMBED_MODEL, "input": texts, "dimensions": EMBED_DIMS},
        timeout=120,
    )
    vectors = np.array([d["embedding"] for d in response.json()["data"]], dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


_embed = embed  # the name used before knowledge.py existed


def build_index() -> int:
    chunks = []
    for path in sorted(SOURCE_DIR.rglob("*.h")):
        chunks += chunk_header(path.relative_to(SOURCE_DIR).as_posix(), path.read_text(encoding="utf-8", errors="replace"))
    print(f"{len(chunks)} chunks, embedding...")
    parts = []
    for i in range(0, len(chunks), 100):
        parts.append(embed(chunks[i : i + 100]))
        if (i // 100) % 10 == 0:
            print(f"  {i}/{len(chunks)}")
    labels = [{"category": JUCE_CATEGORY, "tags": [], "doc_id": ""} for _ in chunks]
    _write(INDEX_DIR, chunks, np.vstack(parts), labels)
    return len(chunks)


def _write(directory: Path, chunks: list[str], vectors: np.ndarray, labels: list[dict]) -> None:
    """Write the three index files so that a reader never sees a half-written set."""
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / "tmp"
    tmp.mkdir(exist_ok=True)
    (tmp / "chunks.json").write_text(json.dumps(chunks), encoding="utf-8")
    (tmp / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
    np.save(tmp / "vectors.npy", vectors.astype(np.float16))
    for name in ("chunks.json", "labels.json", "vectors.npy"):
        os.replace(tmp / name, directory / name)
    shutil.rmtree(tmp, ignore_errors=True)


def _load():
    global _index
    if _index is None:
        names = ("chunks.json", "vectors.npy")
        if not all((INDEX_DIR / n).exists() for n in names):
            if INDEX_DIR != BUNDLED_INDEX_DIR and all((BUNDLED_INDEX_DIR / n).exists() for n in names):
                INDEX_DIR.mkdir(parents=True, exist_ok=True)  # first start with a writable copy: use the image's index
                for n in names + ("labels.json",):
                    if (BUNDLED_INDEX_DIR / n).exists():
                        shutil.copy(BUNDLED_INDEX_DIR / n, INDEX_DIR / n)
            else:  # not in the image: fetch the copy kept on S3
                for n in names + ("labels.json",):
                    storage.download_file(f"knowledge/index/{n}", INDEX_DIR / n)
        if not all((INDEX_DIR / n).exists() for n in names):
            return None
        chunks = json.loads((INDEX_DIR / "chunks.json").read_text(encoding="utf-8"))
        vectors = np.load(INDEX_DIR / "vectors.npy").astype(np.float32)
        labels_file = INDEX_DIR / "labels.json"
        if labels_file.exists():
            labels = json.loads(labels_file.read_text(encoding="utf-8"))
        else:  # the JUCE index built before labels existed
            labels = [{"category": JUCE_CATEGORY, "tags": [], "doc_id": ""} for _ in chunks]
        _index = (chunks, vectors, labels)
    return _index


def update_index(doc_id: str, chunks: list[str], vectors: np.ndarray | None, labels: list[dict]) -> int:
    """Replace the chunks of one document (drop its old rows, add the new ones). Returns the new total."""
    with _lock:
        loaded = _load()
        if loaded is None:  # nothing indexed yet (no JUCE index either): start an index with just this document
            old_chunks, old_vectors, old_labels = [], np.zeros((0, EMBED_DIMS), dtype=np.float32), []
        else:
            old_chunks, old_vectors, old_labels = loaded
        keep = [i for i, lab in enumerate(old_labels) if lab.get("doc_id") != doc_id]
        new_vectors = vectors if vectors is not None else np.zeros((0, EMBED_DIMS), dtype=np.float32)
        all_chunks = [old_chunks[i] for i in keep] + list(chunks)
        all_vectors = np.vstack([old_vectors[keep], new_vectors]) if keep or len(chunks) else old_vectors
        all_labels = [old_labels[i] for i in keep] + list(labels)
        _write(INDEX_DIR, all_chunks, all_vectors, all_labels)
        global _index
        _index = None  # the next search reloads the new files
    return len(all_chunks)


def set_labels(doc_id: str, category: str, tags: list[str]) -> int:
    """Change the labels of a document's chunks. Only metadata changes, so no embedding is needed."""
    with _lock:
        loaded = _load()
        if loaded is None:
            return 0
        chunks, vectors, labels = loaded
        changed = 0
        for lab in labels:
            if lab.get("doc_id") == doc_id:
                lab["category"], lab["tags"] = category, tags
                changed += 1
        if changed:
            _write(INDEX_DIR, chunks, vectors, labels)
            global _index
            _index = None
    return changed


def reusable_vectors(doc_id: str) -> dict[str, np.ndarray]:
    """The stored vectors of a document's chunks, by the hash of their embedding input (for re-embedding)."""
    loaded = _load()
    if not loaded:
        return {}
    _, vectors, labels = loaded
    return {lab["hash"]: vectors[i] for i, lab in enumerate(labels) if lab.get("doc_id") == doc_id and lab.get("hash")}


def set_archived(doc_id: str, archived: bool) -> int:
    """Hide (or show again) a document's chunks in retrieval. Nothing is re-embedded."""
    with _lock:
        loaded = _load()
        if loaded is None:
            return 0
        chunks, vectors, labels = loaded
        changed = 0
        for lab in labels:
            if lab.get("doc_id") == doc_id:
                lab["archived"] = archived
                changed += 1
        if changed:
            _write(INDEX_DIR, chunks, vectors, labels)
            global _index
            _index = None
    return changed


def document_chunks(doc_id: str) -> int:
    loaded = _load()
    return sum(1 for lab in loaded[2] if lab.get("doc_id") == doc_id) if loaded else 0


RERANK_POOL = 8  # candidates per query before reranking
RERANK_SNIPPET = 700  # characters of each candidate shown to the reranker


def _order(queries: list[str], chunks: list[str], rerank) -> list[int]:
    """Indices of the chunks in the order to use them. Without a reranker, or if it fails, keep the input order."""
    if rerank is None or len(chunks) < 2:
        return list(range(len(chunks)))
    try:
        order = rerank(queries, [c[:RERANK_SNIPPET] for c in chunks])
    except Exception as exc:  # a failed rerank must not lose the docs: use the cosine order
        import tracing
        tracing.event("fallback", step="rerank", reason=str(exc)[:200], effect="cosine order kept")
        return list(range(len(chunks)))
    seen = []
    for i in order:
        if isinstance(i, int) and 0 <= i < len(chunks) and i not in seen:
            seen.append(i)
    return seen + [i for i in range(len(chunks)) if i not in seen]


def search(queries: list[str], per_query: int = 4, max_chars: int = 14000, rerank=None, categories=None, tags=None) -> tuple[str, list[dict]]:
    """The best chunks for each query, de-duplicated: (one text block, [{"file", "score"}]).

    `categories` (a set of category names) limits the search to chunks in those categories; None means all.
    `tags` (a set of tag names) limits it to chunks with at least one of those tags; None means no tag filter.
    Retrieval takes a pool of the closest chunks per query (cosine similarity), then `rerank(queries, snippets)`
    orders the pool by usefulness and the best ones fill the context. Empty results if there is no index.
    The score is the cosine similarity of the best query (0 to 1).
    """
    index = _load()
    if index is None or not queries:
        return "", []
    chunks, vectors, labels = index
    wanted = {t.lower() for t in tags} if tags else None
    allowed = np.array([
        not lab.get("archived")
        and (categories is None or lab.get("category") in categories)
        and (wanted is None or bool(wanted.intersection(lab.get("tags") or [])))
        for lab in labels
    ])
    if not allowed.any():
        return "", []
    scores = vectors @ embed(queries).T  # (chunks, queries)
    scores[~allowed] = -np.inf
    pool, seen = [], set()
    for rank in range(max(per_query, RERANK_POOL)):
        for q in range(len(queries)):
            i = int(np.argsort(-scores[:, q])[rank])
            if i not in seen and np.isfinite(scores[i, q]):
                seen.add(i)
                pool.append(i)
    pool = [pool[k] for k in _order(queries, [chunks[i] for i in pool], rerank)]
    out, sources, size = [], {}, 0
    for i in pool[: per_query * len(queries)]:
        if size + len(chunks[i]) > max_chars:
            break
        out.append(chunks[i])
        size += len(chunks[i])
        file = chunks[i].split("]", 1)[0].lstrip("[")
        sources[file] = max(sources.get(file, 0.0), round(float(scores[i].max()), 3))
    found = [{"file": f, "score": sc} for f, sc in sorted(sources.items(), key=lambda kv: -kv[1])]
    return "\n\n---\n\n".join(out), found


def retrieve(queries: list[str], per_query: int = 4, max_chars: int = 14000, rerank=None, categories=None, tags=None) -> str:
    return search(queries, per_query, max_chars, rerank, categories, tags)[0]
