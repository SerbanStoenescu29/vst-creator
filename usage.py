"""Token usage per model call: logged, and sent to the chat page as {"usage": {...}} stream events."""

import logging

from langgraph.config import get_stream_writer

log = logging.getLogger("vst")


def record(label: str, model: str, usage_metadata: dict) -> dict:
    """Log one call's tokens and stream them to the page. Outside a graph run only the log is written."""
    entry = {
        "label": label,
        "model": model,
        "input": int(usage_metadata.get("input_tokens", 0)),
        "output": int(usage_metadata.get("output_tokens", 0)),
    }
    entry["total"] = entry["input"] + entry["output"]
    log.info("tokens %s (%s): in %d, out %d", label, model, entry["input"], entry["output"])
    try:
        get_stream_writer()({"usage": entry})
    except Exception:  # not inside a graph run (for example in a script)
        pass
    return entry
