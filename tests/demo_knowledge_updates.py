"""Demonstrates document updates on a running server (localhost by default).

    python tests/demo_knowledge_updates.py

It uses the admin account from .env (ADMIN_USERNAME, ADMIN_PASSWORD) and creates one test document, which it deletes
at the end. It shows that:
  1. uploading the same file again creates no duplicate and embeds nothing;
  2. the same content under another name is rejected;
  3. replacing a document changes the answer, and only the changed chunk is embedded again;
  4. archiving hides a document from retrieval, and restoring shows it again;
  5. deleting removes it from retrieval.
"""

import io
import os
import sys
import time

import httpx
from docx import Document
from dotenv import load_dotenv

load_dotenv()
BASE = os.getenv("DEMO_URL", "http://127.0.0.1")
NAME = "demo-gain-notes.docx"
QUERY = "default gain of the Gain Pro plugin"

DEFAULT_V1 = "default gain of the Gain Pro plugin is 0 dB"
DEFAULT_V2 = "default gain of the Gain Pro plugin is 6 dB"

V1 = [
    ("Gain Pro defaults", "The default gain of the Gain Pro plugin is 0 dB. The gain slider ranges from -24 dB to +24 dB."),
    ("Mute behaviour", "The mute button silences the output without changing the gain value."),
]
V2 = [
    ("Gain Pro defaults", "The default gain of the Gain Pro plugin is 6 dB. The gain slider ranges from -24 dB to +24 dB."),
    ("Mute behaviour", "The mute button silences the output without changing the gain value."),
]


def docx_bytes(sections) -> bytes:
    doc = Document()
    for heading, text in sections:
        doc.add_heading(heading, level=1)
        doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class Client:
    def __init__(self):
        self.http = httpx.Client(base_url=BASE, timeout=300)
        r = self.http.post("/api/login", json={"username": os.environ["ADMIN_USERNAME"],
                                               "password": os.environ["ADMIN_PASSWORD"]})
        if r.status_code != 200:
            sys.exit(f"admin sign-in failed: {r.status_code}")

    def upload(self, name, data):
        r = self.http.post("/api/knowledge/documents", files={"file": (name, data, "application/octet-stream")})
        if r.status_code != 200:
            return None, r.json().get("detail")
        return self.wait(r.json()["id"]), None

    def wait(self, doc_id):
        d = {}
        for _ in range(120):
            d = self.http.get(f"/api/knowledge/documents/{doc_id}").json()
            if d["status"] in ("indexed", "failed"):
                time.sleep(1)  # the trace is stored just after the status changes
                return d
            time.sleep(2)
        return d

    def embedding_span(self, doc_id):
        """The last embedding span for this document: how many chunks were reused and how many embedded."""
        traces = self.http.get("/api/traces", params={"conversation": doc_id, "limit": 5}).json()["traces"]
        for t in traces:
            detail = self.http.get(f"/api/traces/{t['id']}").json()
            for s in detail["spans"]:
                if s["name"] == "embedding":
                    return s["attrs"]
        return None

    def search(self, text=QUERY):
        return self.http.get("/api/knowledge/search", params={"q": text}).json()

    def documents(self):
        return self.http.get("/api/knowledge/documents").json()["documents"]


def mentions(result, needle) -> bool:
    return needle in result.get("text", "")


def main():
    c = Client()
    ok = True

    def check(label, passed):
        nonlocal ok
        ok = ok and passed
        print(f"  [{'PASS' if passed else 'FAIL'}] {label}")

    print("1. First upload")
    v1 = docx_bytes(V1)
    doc, err = c.upload(NAME, v1)
    print(f"   status: {doc and doc['status']} {err or ''}")
    doc_id = doc["id"]
    print(f"   search finds the v1 default: {mentions(c.search(), DEFAULT_V1)}")
    chunks_before = doc["chunk_count"]

    print("2. The same file again")
    before = len([d for d in c.documents() if d["source"] == NAME])
    again, err = c.upload(NAME, v1)
    after = len([d for d in c.documents() if d["source"] == NAME])
    check("no second document is created", before == after == 1)
    check("chunk count unchanged", again["chunk_count"] == chunks_before)
    check("version unchanged", again["version"] == doc["version"])

    print("3. The same content under another name")
    other, err = c.upload("copy-of-gain-notes.docx", v1)
    check("rejected with a reason", other is not None and other["status"] == "failed"
          and "already in the knowledge base" in (other["error"] or ""))
    print(f"   reason: {other and other['error']}")

    print("4. Replacing the document (only the defaults section changes)")
    replaced, err = c.upload(NAME, docx_bytes(V2))
    print(f"   status: {replaced and replaced['status']} version: {replaced and replaced['version']}")
    span = c.embedding_span(doc_id)
    print(f"   embedding: {span and span.get('reused')} chunk(s) reused, {span and span.get('embedded')} re-embedded")
    check("version went up", replaced["version"] == doc["version"] + 1)
    check("unchanged chunks were reused", span is not None and span.get("reused", 0) >= 1)
    check("only changed chunks were embedded", span is not None and span.get("embedded", 0) < chunks_before + 1)
    answer = c.search()
    check("the answer now says 6 dB", mentions(answer, DEFAULT_V2))
    check("the old 0 dB fact is gone from retrieval", not mentions(answer, DEFAULT_V1))

    print("5. Archive, then restore")
    c.http.post(f"/api/knowledge/documents/{doc_id}/archive", json={"archived": True})
    check("archived document is not retrieved", not mentions(c.search(), DEFAULT_V2))
    c.http.post(f"/api/knowledge/documents/{doc_id}/archive", json={"archived": False})
    check("restored document is retrieved again", mentions(c.search(), DEFAULT_V2))

    print("6. Delete")
    r = c.http.delete(f"/api/knowledge/documents/{doc_id}")
    check("delete succeeds", r.status_code == 200)
    check("deleted document is not retrieved", not mentions(c.search(), DEFAULT_V2))
    check("no document with this name is left", not [d for d in c.documents() if d["source"] == NAME])

    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
