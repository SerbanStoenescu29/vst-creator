FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py server.py auth.py chats.py sample_code.py github_build.py rag.py agent.py spec.py guardrails.py resilience.py storage.py knowledge.py usage.py memory.py tracing.py ./
COPY rag_data/index ./rag_data/index
COPY static ./static

RUN useradd -m app && mkdir -p /data/output && chown app /data/output
ENV OUTPUT_DIR=/data/output RAG_INDEX_DIR=/data/output/index
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')" || exit 1

# One worker: conversations are kept in memory.
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
