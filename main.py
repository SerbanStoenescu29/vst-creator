"""Minimalist VST requirements chat built with LangGraph.

Flow:
    collect    -> the user describes what they want
    assistant  -> the model answers in JSON; a conditional edge reads "action":
                  reply    -> back to collect (clarify / ask again)
                  continue -> ask_ui: "do you have a picture of the UI?" (the model decides yes/no)
                      no  -> fetch_sample
                      yes -> ask_image (a picture is required) -> analyze_ui -> fetch_sample
                  fetch_sample -> retrieve_docs (RAG over the JUCE docs) -> write_code -> save_files -> build_plugin -> wait_for_build -> END (success)
                  wait_for_build failed -> retrieve_docs -> write_code again, with the build errors

Run it two ways:

    python main.py                       the terminal
    langgraph dev --allow-blocking       LangGraph Studio, in the browser
"""

# CORPORATE TLS: use the OS certificate store (see truststore). Must run before
# anything opens a connection. Harmless if truststore is not installed.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

import json
import logging
import os
import re
import sys
import uuid
from pathlib import Path
from typing import TypedDict

import httpx
from dotenv import load_dotenv
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.config import get_stream_writer
from langgraph.types import Command, interrupt
from langsmith import traceable

from github_build import download_plugin, trigger_build, wait_for_build as poll_build
import agent
import guardrails
import resilience
import spec as spec_mod
import rag
import usage
import memory
import tracing
from sample_code import fetch_sample_code

log = logging.getLogger("vst")

# Load .env at import time: LangGraph Studio imports this file and never calls main().
load_dotenv()

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1")
REQUIRED_ENV_VARS = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY"]

# Context budgets (estimated tokens, about 4 characters per token).
KNOWLEDGE_MODEL = os.getenv("KNOWLEDGE_MODEL", "gpt-4.1-mini")  # cheap model for summaries and labels
CONVERSATION_BUDGET_TOKENS = 5000  # the chat history sent to the assistant; older messages are summarized
CODE_GENERATION_BUDGET_TOKENS = 30000  # budget for the code agent. Documented only: not enforced yet
RECENT_MESSAGES_KEPT = 4  # the newest messages are never summarized

SYSTEM_PROMPT = """You are a VST3 plugin generator for Windows.

Answer only on VST3 plugin related questions.

Do not talk about code and do not suggest coding frameworks. Do not promise to deliver anything other than the plugin, do not promise to deliver a user manual or any auxiliary items.

The answer will be in a JSON format.

Also include "remember": a list of {"key": short name, "value": the preference} for preferences the user states
for future plugins (for example UI style or naming conventions). Use [] when there are none. Never store facts about
one plugin. Earlier messages may be out of date: when they conflict with the current message or with the JUCE
documentation, follow the current message and the documentation.

Clarify with the user that the instructions are correct and complete.

You may ask if the user has UI design preferences, but do not ask for pictures yet.

When the user does not confirm, your output should be:
{
"action": "reply",
"answer": <your answer to the user>,
"spec": <the specification below, as far as you can draft it, or omit it if there is nothing to draft yet>
}

When the user confirms that everything is correct and complete, the answer in this case should be:
{
"action" : "continue",
"full_description": full detailed description of what the user wants,
"spec": <the specification below, complete>
}

The specification is a JSON object:
{
"name": short plugin name,
"type": "effect" or "instrument" or "midi_effect",
"summary": one sentence,
"parameters": [{"name": ..., "min": number, "max": number, "default": number, "unit": "Hz" or "dB" or "%" or "" ...}],
"ui_elements": [e.g. "rotary knob for each parameter", "level meter"],
"presets": [names, may be empty],
"missing": [things the user did not specify and you could not reasonably choose],
"assumptions": [values or choices you decided yourself because the user did not say]
}
Every plugin needs at least one parameter. Never invent facts silently: list them under "assumptions".
"""


WRITE_CODE_PROMPT = """You are a VST3 plugin generator for Windows.
Given the following sample files:
CMakeLists.txt:
{cmake_lists}

PluginEditor.h:
{plugin_editor_h}

PluginEditor.cpp:
{plugin_editor_cpp}

PluginProcessor.h:
{plugin_processor_h}

PluginProcessor.cpp:
{plugin_processor_cpp}

And the following description:

{description}

{rag_context}{previous_attempt}Generate a VST3 plugin with C++ and Juce.

Rules:
 - do not change the CMakeLists.txt file and do not generate a new one.
 - do not add new dependencies
 - make sure that all your JUCE API calls are compatible with Juce 8.0.8
- you are an agent with tools: use search_juce_docs whenever you are unsure about a JUCE class, method or signature,
  use validate_code on your files, fix any problems it reports, and finish by calling submit_plugin with the
  complete content of all four files. Do not print the files as text.
- Pay special attention to the initialization and rendering
  order of UI components.
- Initialize all UI components and their dependencies before
  triggering layout or rendering operations.
- Ensure that paint() and resized() never access uninitialized
  UI components, pointers or parameter attachments.
- Take into account that setSize() may trigger resized()
  before the constructor has finished executing.
"""



class VSTInfo(TypedDict, total=False):
    user_id: int  # the signed-in user; preferences are kept per user
    summary: str  # summary of the older messages that are no longer sent in full
    summary_covered: int  # how many messages the summary covers
    description: str
    messages: list  # chat history sent to the model
    action: str  # "reply" or "continue", from the model's JSON
    spec: dict  # the structured plugin specification (spec.py)
    agent_trace: list  # tool calls the code agent made: [{"tool", "input", "result"}]
    rag_sources: list  # [{"file", "score"}] found by retrieve_docs
    agent_notes: dict  # {"ungrounded": [...], "assumptions": [...]} from the code agent
    report: dict  # sources, assumptions and review flags shown to the user
    ui_notice: str  # why the last UI picture was not accepted
    ui_rejects: int  # pictures rejected so far
    rag_context: str  # JUCE documentation found by retrieve_docs
    sample_code: dict  # {cmake_lists, plugin_editor_cpp, ...} fetched once confirmed
    generated_code: dict  # {plugin_editor_h, plugin_editor_cpp, plugin_processor_h, plugin_processor_cpp}
    output_dir: str  # project folder (CMakeLists.txt + Source/) the sources were saved to
    build_branch: str  # GitHub branch the project was pushed to for the build
    build_url: str  # GitHub Actions page for the build workflow
    build_status: str  # "success", "failed" or "timeout"
    build_error: str  # compiler/CMake errors from the last failed build
    build_attempts: int  # how many builds have been started
    build_message: str  # final message shown to the user
    plugin_zip: str  # the built VST3 (zip) downloaded from the GitHub Actions artifact
    ui_choice: str  # "yes" / "no": does the user have a picture of the UI design
    ui_image: str  # the picture as a data URL, until it has been analysed
    answer: str  # what to show the user when action == "reply"


@traceable(
    run_type="llm",
    name="openai",
    metadata={"ls_provider": "openai", "ls_model_name": OPENAI_MODEL},
)
def _openai_llm(messages, temperature, json_mode=False, model=None):
    url = os.getenv("OPENAI_CHAT_URL", "https://api.openai.com/v1/chat/completions")
    api_key = os.environ["OPENAI_API_KEY"]
    response = resilience.post(
        url,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model or OPENAI_MODEL,
            "messages": messages,
            "temperature": temperature,
            # JSON mode: the reply is always valid JSON, so the assistant's action is never lost to a syntax slip
            **({"response_format": {"type": "json_object"}} if json_mode else {}),
        },
        timeout=180,
    )
    data = response.json()
    usage = data.get("usage") or {}
    return {
        "messages": [data["choices"][0]["message"]],
        "usage_metadata": {
            "input_tokens": int(usage.get("prompt_tokens", 0)),
            "output_tokens": int(usage.get("completion_tokens", 0)),
            "total_tokens": int(usage.get("total_tokens", 0)),
        },
    }


def prompt_text(messages: list) -> str:
    """The messages as plain text for a trace. Pictures are replaced by a marker (their data is not stored)."""
    parts = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            content = "\n".join("[picture]" if p.get("type") == "image_url" else str(p.get("text", "")) for p in content)
        parts.append(f"[{m.get('role')}]\n{content}")
    return "\n\n".join(parts)


def call_openai(messages, temperature=0.3, label="OpenAI call", json_mode=False, model=None):
    model_name = model or OPENAI_MODEL
    system = next((m.get("content") for m in messages if m.get("role") == "system"), "")
    with tracing.span("model_call", label=label, model=model_name, prompt_fingerprint=tracing.fingerprint(str(system)),
                      prompt=prompt_text(messages)) as s:
        result = _openai_llm(messages, temperature, json_mode, model)
        u = result["usage_metadata"]
        s["attrs"].update(input_tokens=u["input_tokens"], output_tokens=u["output_tokens"],
                          cost_usd=tracing.cost_of(model_name, u["input_tokens"], u["output_tokens"]))
    usage.record(label, model_name, u)
    return result["messages"][0]["content"]


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

def parse_reply(raw: str) -> dict:
    """Parse the model's JSON answer. Unparseable output is treated as a reply."""
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get("action") in ("reply", "continue"):
            return data
    except json.JSONDecodeError:
        pass
    return {"action": "reply", "answer": raw.strip()}


def _unwrap(value) -> tuple[str, str]:
    """A resume value is plain text (terminal) or {"text", "image"} (web page, image as a data URL)."""
    if isinstance(value, dict):
        return str(value.get("text") or ""), str(value.get("image") or "")
    return str(value or ""), ""


def collect(state: VSTInfo) -> dict:
    """Show the model's last answer (or the opening question) and read the user's reply."""
    prompt = state.get("answer") or "What would you like me to do?"
    user_text, _ = _unwrap(interrupt(prompt))
    messages = list(state.get("messages") or [])
    messages.append({"role": "user", "content": user_text})
    return {"messages": messages}


SUMMARY_PROMPT = """Summarize this conversation between a user and a VST3 plugin assistant in at most 150 words.
Keep the plugin being designed, the choices and parameters the user agreed on, and the open questions. Plain text."""


def _tokens(content) -> int:
    return len(str(content)) // 4 + 1


def _summarize(previous: str, chunk: list) -> str:
    text = "\n".join(f"{m['role']}: {str(m['content'])[:1500]}" for m in chunk)
    if previous:
        text = f"Previous summary:\n{previous}\n\nNew messages:\n{text}"
    return call_openai(
        [{"role": "system", "content": SUMMARY_PROMPT}, {"role": "user", "content": text}],
        temperature=0, label="Conversation summary", model=KNOWLEDGE_MODEL,
    ).strip()


def _fit_history(messages: list, summary: str, covered: int) -> tuple[list, str, int]:
    """The messages to send, within CONVERSATION_BUDGET_TOKENS. Older messages are folded into the summary."""
    def cost(start: int) -> int:
        return sum(_tokens(m["content"]) for m in messages[start:]) + (_tokens(summary) if summary else 0)

    if cost(covered) <= CONVERSATION_BUDGET_TOKENS:
        return messages[covered:], summary, covered
    k = covered
    while k < len(messages) - RECENT_MESSAGES_KEPT and cost(k) > CONVERSATION_BUDGET_TOKENS:
        k += 1
    if k > covered:
        summary = _summarize(summary, messages[covered:k])
        covered = k
    return messages[covered:], summary, covered


def preferences_block(user_id) -> str:
    if not user_id:
        return ""
    items = memory.list_prefs(user_id)
    if not items:
        return ""
    lines = "\n".join(f"- {p['key']}: {p['value']}" for p in items)
    return ("\n\nStored preferences of this user. Apply them to the plugin unless the current message changes them; "
            "they never override the current message or the JUCE documentation:\n" + lines)


# Topics answered from the knowledge base in the chat (mixing, mastering, music theory, VST plugin coding).
CHAT_TOPICS_PROMPT = """Decide whether the user's latest message asks about one of these topics: mixing, mastering,
music theory, writing VST plugin code (JUCE, DSP, audio processing), or any question about a specific named plugin:
its features, specifications, limits, controls, presets, or how it compares with another plugin. Such a question is on
topic even if the knowledge base may not contain the answer. A request to build a new plugin is not such a question
unless it asks how something works.
Examples that ARE on topic: "How do I set up the Waves SSL channel for vocals?", "What does the ratio knob do on the
FabFilter Pro-C 2?", "What is the maximum delay time supported by the EchoPro plugin?", "How do I master a song to -14
LUFS?", "What is a minor pentatonic scale?", "How do I add a low-pass filter in JUCE?".
Examples that are NOT on topic: "Build me a gain plugin with one slider.", "Hello", "Save my preference".
Answer only with a JSON object: {{"reason": "one short sentence", "topic": true or false, "query": "a short search query in English for the knowledge base"}}.

Latest message:
{message}"""

CHAT_CATEGORIES = {"music theory", "audio engineering theory", "DSP theory", "JUCE API"}


def _last_user_text(messages: list) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            content = m.get("content")
            if isinstance(content, list):  # a message with a picture: use its text parts
                return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
            return str(content or "")
    return ""


def chat_docs(messages: list) -> tuple[str, list[dict]]:
    """If the latest message is about a knowledge topic, search the knowledge base for it (RAG).
    Returns the excerpts (empty when there is nothing to add) and their sources."""
    text = _last_user_text(messages).strip()
    if not text:
        return "", []
    try:
        decision = json.loads(call_openai(
            [{"role": "user", "content": CHAT_TOPICS_PROMPT.format(message=text[:2000])}],
            temperature=0, label="Chat topic check", json_mode=True, model=KNOWLEDGE_MODEL))
    except Exception:
        return "", []
    if not decision.get("topic"):
        return "", []
    query = str(decision.get("query") or text)[:500]
    try:
        with tracing.span("retrieve", queries=[query], categories=sorted(CHAT_CATEGORIES), purpose="chat") as s:
            context, sources = rag.search([query], per_query=4, max_chars=6000, categories=CHAT_CATEGORIES)
            s["attrs"].update(chunks_chars=len(context), sources=sources)
    except Exception as exc:  # no index or embedding failure: answer without the excerpts
        tracing.event("fallback", step="chat retrieval", error=repr(exc)[:300])
        return "", []
    return context, sources


CONFIRM_PROMPT = """The assistant asked the user to confirm a plugin specification before anything is built.

Assistant's last message:
{last}

User's latest message:
{message}

Does the user confirm that the specification is correct and complete, and ask to start building now?
Count as confirmed only a clear agreement with the specification, such as "yes", "go ahead", "build it" or
"looks good, start". Not confirmed: a request to see, give, show or repeat the specification ("give me the specs"),
a question, a change, or anything unclear.
Answer only with a JSON object: {{"confirmed": true or false}}."""


def user_confirms(messages: list) -> bool:
    """Start building only when the user's latest message confirms the specification (checked separately from the
    assistant's own decision, so a request to see the specification is never taken as a confirmation)."""
    text = _last_user_text(messages).strip()
    if not text:
        return False
    previous = ""
    for m in reversed(messages[:-1]):
        if m.get("role") == "assistant":
            previous = str(m.get("content") or "")[:1500]
            break
    try:
        data = json.loads(call_openai(
            [{"role": "user", "content": CONFIRM_PROMPT.format(last=previous, message=text[:1000])}],
            temperature=0, label="Confirmation check", json_mode=True, model=KNOWLEDGE_MODEL))
    except Exception:
        return False  # when in doubt, ask again instead of building
    return data.get("confirmed") is True


def assistant(state: VSTInfo) -> dict:
    """Ask the model; its JSON answer decides what happens next."""
    messages = state["messages"]
    sent, summary, covered = _fit_history(messages, state.get("summary", ""), state.get("summary_covered", 0))
    system = [{"role": "system", "content": SYSTEM_PROMPT + preferences_block(state.get("user_id"))}]
    if summary:
        system.append({"role": "system", "content": "Earlier conversation (summarized; the messages below are newer and win): " + summary})
    context, doc_sources = chat_docs(messages)
    if context:
        system.append({"role": "system", "content": (
            "Knowledge base excerpts for the latest question. Use them for the answer and name the source files you used. "
            "If they do not cover the question, say what is uncertain instead of guessing.\n\n" + context)})
    raw = call_openai([*system, *sent], label="Assistant (spec)", json_mode=True)
    data = parse_reply(raw)
    messages = [*messages, {"role": "assistant", "content": raw.strip()}]
    for item in data.get("remember") or []:  # preferences the user stated: stored now and announced in the page
        if state.get("user_id") and isinstance(item, dict):
            try:
                saved = memory.save(state["user_id"], str(item.get("key", "")), str(item.get("value", "")))
            except memory.PreferenceError as exc:
                log.info("preference not stored: %s", exc)
                continue
            get_stream_writer()({"memory": {"key": saved["key"], "value": saved["value"]}})
    spec_data = data.get("spec")
    spec_text = spec_mod.format_spec(spec_data)
    if data["action"] == "continue" and not user_confirms(messages):
        # The model moved on without a confirmation: show the specification and ask again.
        answer = "Here is the specification as I understand it. Reply 'yes, build it' to start, or tell me what to change."
        messages[-1] = {"role": "assistant", "content": json.dumps({"action": "reply", "answer": answer})}
        data = {"action": "reply", "answer": answer}
    if data["action"] == "continue":
        problems = spec_mod.validate(spec_data)
        if not problems:
            description = f"{data.get('full_description', '')}\n\n{spec_text}".strip()
            return {"messages": messages, "action": "continue", "description": description, "spec": spec_data,
                    "summary": summary, "summary_covered": covered}
        # The model confirmed too early: ask for what the specification still lacks instead of building.
        answer = "Before I start building, I still need: " + "; ".join(problems) + "."
        messages[-1] = {"role": "assistant", "content": json.dumps({"action": "reply", "answer": answer})}
        data = {"answer": answer}
        spec_text = spec_mod.format_spec(spec_data)
    answer = guardrails.scrub_reply(str(data.get("answer", "")))
    if doc_sources:
        names = sorted({src["file"] for src in doc_sources})
        answer = f"{answer}\n\nSources: " + ", ".join(names)
    if spec_text:
        answer = f"{answer}\n\n{spec_text}"
    return {"messages": messages, "action": "reply", "answer": answer, "summary": summary, "summary_covered": covered}


def fetch_sample(state: VSTInfo) -> dict:
    """Download the sample plugin sources and keep them in the state."""
    get_stream_writer()({"status": "Fetching sample"})
    return {"sample_code": fetch_sample_code()}


SEARCH_QUERIES_PROMPT = """You help write a JUCE 8 VST3 plugin. From the plugin description{error_hint} below, list up to 6 short
search queries (JUCE class names, methods or concepts) whose API documentation is needed to write the code
correctly. Answer only with a JSON array of strings. Prioritize specific JUCE class and method names over generic audio processing concepts.
Avoid redundant queries and cover different aspects of the plugin implementation.

Description:
{description}
{error}"""


RERANK_PROMPT = """You rank JUCE documentation snippets for writing a plugin.

Plugin description:
{description}

Search queries:
{queries}

Snippets:
{snippets}

Answer only with a JSON array of the snippet numbers that help most with writing this plugin, most useful first.
Judge relevance against the plugin description, not only against the queries: prefer snippets for the classes,
parameters and features the plugin needs, and leave out snippets that are off-topic for it.
Use at most 12 numbers."""


def rerank_docs(description: str, queries: list[str], snippets: list[str]) -> list[int]:
    """Order the retrieved JUCE doc snippets by usefulness for the plugin and the queries (an LLM reranker)."""
    shown = "\n\n".join(f"[{i}] {snip}" for i, snip in enumerate(snippets))
    prompt = RERANK_PROMPT.format(
        description=description, queries="\n".join(f"- {q}" for q in queries), snippets=shown
    )
    text = call_openai([{"role": "user", "content": prompt}], temperature=0, label="Reranking JUCE docs")
    return [int(i) for i in json.JSONDecoder().raw_decode(text[text.index("["):])[0]]


# Knowledge categories the code writer may use. Music theory is for the plugin design, not the code.
CODING_CATEGORIES = {"JUCE API", "DSP theory", "UI design"}


def retrieve_docs(state: VSTInfo) -> dict:
    """Look up the JUCE documentation relevant to the plugin (and to the last build error) for write_code."""
    get_stream_writer()({"status": "Searching the JUCE docs"})
    error = state.get("build_error") or ""
    prompt = SEARCH_QUERIES_PROMPT.format(
        error_hint=" and the build errors" if error else "",
        description=state["description"],
        error=f"\nBuild errors:\n{error[:3000]}" if error else "",
    )
    try:
        text = call_openai([{"role": "user", "content": prompt}], temperature=0, label="Docs search queries")
        queries = [str(q) for q in json.JSONDecoder().raw_decode(text[text.index("["):])[0]][:6]
    except Exception:
        queries = []
    queries = queries or [state["description"][:1000]]
    try:
        with tracing.span("retrieve", queries=queries, categories=sorted(CODING_CATEGORIES)) as s:
            context, sources = rag.search(
                queries,
                rerank=lambda q, snips: rerank_docs(state["description"], q, snips),
                categories=CODING_CATEGORIES,
            )
            s["attrs"].update(chunks_chars=len(context), sources=sources)
    except Exception as exc:  # missing index or embedding failure: write the code without the docs
        tracing.event("fallback", step="retrieve", reason=str(exc)[:200], effect="code written without JUCE docs")
        context, sources = "", []
    if context:
        context = f"Relevant JUCE 8.0.8 API documentation (use it to get the signatures right):\n\n{context}\n\n"
    return {"rag_context": context, "rag_sources": sources}


def write_code(state: VSTInfo) -> dict:
    """Ask the model to write the plugin sources from the samples and the description."""
    if state.get("build_error"):
        get_stream_writer()({"status": "Build failed - fixing the code"})
    else:
        get_stream_writer()({"status": "Writing code"})
    previous_attempt = ""
    if state.get("build_error"):
        previous = state["generated_code"]
        files = "\n\n".join(f"{OUTPUT_FILES[k]}:\n{previous[k]}" for k in OUTPUT_FILES)
        previous_attempt = (
            "A previous attempt generated the following files:\n\n"
            f"{files}\n\n"
            "That attempt failed to build with the following errors:\n\n"
            f"{state['build_error']}\n\n"
            "Fix these errors. Return the complete corrected files.\n\n"
        )
    values = {**state["sample_code"], "description": state["description"], "rag_context": state.get("rag_context", ""), "previous_attempt": previous_attempt}
    # One pass, so braces inside the substituted text are never treated as placeholders.
    prompt = re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), WRITE_CODE_PROMPT)
    files, trace, notes = agent.run(prompt, state["sample_code"], on_status=lambda text: get_stream_writer()({"status": text}))
    return {"generated_code": files, "agent_trace": [*(state.get("agent_trace") or []), *trace], "agent_notes": notes}


OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "output"))

# generated_code key -> file name written under <run folder>/Source/ (CMakeLists.txt goes in the run folder)
OUTPUT_FILES = {
    "plugin_editor_h": "PluginEditor.h",
    "plugin_editor_cpp": "PluginEditor.cpp",
    "plugin_processor_h": "PluginProcessor.h",
    "plugin_processor_cpp": "PluginProcessor.cpp",
}


def save_files(state: VSTInfo) -> dict:
    """Write the project (CMakeLists.txt + the four generated sources) to a new folder per run."""
    get_stream_writer()({"status": "Saving files"})
    project_dir = OUTPUT_DIR / uuid.uuid4().hex
    source_dir = project_dir / "Source"
    source_dir.mkdir(parents=True)
    (project_dir / "CMakeLists.txt").write_text(state["sample_code"]["cmake_lists"], encoding="utf-8")
    for key, filename in OUTPUT_FILES.items():
        (source_dir / filename).write_text(state["generated_code"][key], encoding="utf-8")
    return {"output_dir": str(project_dir)}


def build_plugin(state: VSTInfo) -> dict:
    """Push the project to a GitHub branch and trigger the Visual Studio build workflow."""
    get_stream_writer()({"status": "Building plugin"})
    branch = f"build/{Path(state['output_dir']).name}"
    url = trigger_build(state["output_dir"], branch)
    return {
        "build_branch": branch,
        "build_url": url,
        "build_attempts": state.get("build_attempts", 0) + 1,
    }


WEAK_MATCH_SCORE = 0.45  # a doc match below this cosine similarity is not a real match (nonsense queries score ~0.37)


def make_report(state: VSTInfo) -> dict:
    """What the user should know about the result: sources used, what is uncertain, and whether to review it."""
    sources = {}
    for src in [*(state.get("rag_sources") or []), *(s for t in state.get("agent_trace") or [] for s in t.get("sources", []))]:
        sources[src["file"]] = max(sources.get(src["file"], 0.0), src["score"])
    sources_list = [{"file": f, "score": sc} for f, sc in sorted(sources.items(), key=lambda kv: -kv[1])]
    spec = state.get("spec") or {}
    notes = state.get("agent_notes") or {}
    assumptions = [*(spec.get("assumptions") or []), *notes.get("assumptions", [])]
    missing = list(spec.get("missing") or [])
    ungrounded = list(notes.get("ungrounded", []))
    rejected = sum(1 for t in state.get("agent_trace") or [] if t["tool"] == "submit_plugin" and t["result"] != "accepted")
    reasons = []
    if state.get("build_status") != "success":
        reasons.append("The plugin did not build successfully.")
    if state.get("build_attempts", 1) > 1:
        reasons.append(f"The build needed {state['build_attempts']} attempts.")
    if not sources_list:
        reasons.append("No JUCE documentation was found for this plugin.")
    elif sources_list[0]["score"] < WEAK_MATCH_SCORE:
        reasons.append("The JUCE documentation found is only a weak match.")
    if ungrounded:
        reasons.append("Some JUCE APIs were used without documentation to confirm them.")
    if missing:
        reasons.append("Some requirements were never specified.")
    if rejected:
        reasons.append(f"The generated code failed the automatic checks {rejected} time(s) before it was accepted.")
    return {
        "sources": sources_list[:12],
        "assumptions": assumptions,
        "missing": missing,
        "ungrounded": ungrounded,
        "review": bool(reasons),
        "review_reasons": reasons,
    }


BUILD_TIMEOUT_MINUTES = 20
MAX_BUILD_ATTEMPTS = int(os.getenv("MAX_BUILD_ATTEMPTS", "3"))


def wait_for_build(state: VSTInfo) -> dict:
    """Wait (up to 20 minutes) for the GitHub Actions build and record the outcome."""
    writer = get_stream_writer()
    attempt = f"attempt {state['build_attempts']}/{MAX_BUILD_ATTEMPTS}"
    writer({"status": f"Waiting for build ({attempt})"})
    result = poll_build(
        state["build_branch"],
        BUILD_TIMEOUT_MINUTES * 60,
        on_wait=lambda secs: writer({"status": f"Waiting for build ({attempt}, {secs // 60} min)"}),
    )
    update = {"build_status": result["status"], "build_url": result["url"] or state["build_url"]}
    update["report"] = make_report({**state, **update})
    if result["status"] == "success":
        update["build_error"] = ""
        writer({"status": "Downloading plugin"})
        try:
            update["plugin_zip"] = download_plugin(result["run_id"], Path(state["output_dir"]) / "vst3.zip")
            update["build_message"] = "Build succeeded! Your VST3 plugin is ready - download it below."
        except (RuntimeError, httpx.HTTPError) as e:
            update["build_message"] = (
                f"The build succeeded, but the plugin could not be downloaded ({e}). "
                f"You can get it from the Artifacts section of {result['url']}"
            )
    else:
        update["build_error"] = result["error"]
    return update


def route_after_build(state: VSTInfo) -> str:
    if state["build_status"] == "success":
        return "done"
    if state["build_status"] == "failed" and state["build_attempts"] < MAX_BUILD_ATTEMPTS:
        return "retry"
    return "give_up"


def give_up(state: VSTInfo) -> dict:
    if state["build_status"] == "timeout":
        why = f"The build did not finish within {BUILD_TIMEOUT_MINUTES} minutes."
    else:
        why = f"The build still failed after {state['build_attempts']} attempts.\n\n{state['build_error']}"
    return {"build_message": f"{why}\n\nDetails: {state['build_url']}", "report": make_report(state)}


UI_QUESTION = "Do you have a picture of the UI design you want for the plugin? (yes or no)"
UI_PICTURE_PROMPT = "Great! Please attach the picture of your UI design (use the paperclip button)."
UI_PICTURE_AGAIN = "I still need the picture. Please attach it with the paperclip button."

YES_NO_PROMPT = """\
The user was asked whether they have a picture of the UI design they want for their audio plugin.
Decide from their answer whether they said yes or no.
Reply with exactly one lowercase word: yes or no."""

ANALYZE_UI_PROMPT = """\
You are a UI analyst for audio plugins. Describe the plugin user interface in the picture in as much detail as possible
so that a developer can recreate it: the window size and proportions, the layout and every panel or section,
each control (knobs, sliders, buttons, switches, meters, displays, drop-downs) with its label, position, relative size
and likely function, the colour palette, fonts, textures and overall visual style. Answer in plain text.

If the picture is NOT a user interface of an audio plugin or music software (for example a photo of a person or place,
a screenshot of something else, a document, or any inappropriate or explicit image), do not describe it. Answer with
exactly one line: REJECT: <short reason>"""


def ask_ui(state: VSTInfo) -> dict:
    """Ask whether the user has a picture of the UI; the model decides if the answer is yes or no."""
    text, image = _unwrap(interrupt(UI_QUESTION))
    if image:  # they attached the picture right away: that is a yes
        return {"ui_choice": "yes", "ui_image": image}
    answer = call_openai(
        [{"role": "system", "content": YES_NO_PROMPT}, {"role": "user", "content": text}],
        temperature=0,
        label="UI picture question",
    )
    return {"ui_choice": "yes" if answer.strip().lower().startswith("yes") else "no"}


def route_after_ui_question(state: VSTInfo) -> str:
    return "yes" if state["ui_choice"] == "yes" else "no"


def ask_image(state: VSTInfo) -> dict:
    """Require a picture: keep asking until one is attached."""
    if state.get("ui_image"):
        return {}
    prompt = state.get("ui_notice") or UI_PICTURE_PROMPT
    while True:
        _, image = _unwrap(interrupt(prompt))
        if image:
            return {"ui_image": image, "ui_notice": ""}
        prompt = UI_PICTURE_AGAIN


def analyze_ui(state: VSTInfo) -> dict:
    """Describe the UI picture and add the description to the plugin description."""
    get_stream_writer()({"status": "Analyzing the UI picture"})
    analysis = call_openai(
        [
            {"role": "system", "content": ANALYZE_UI_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": "Describe this plugin UI."},
                {"type": "image_url", "image_url": {"url": state["ui_image"]}},
            ]},
        ],
        temperature=0.2,
        label="UI picture analysis",
    ).strip()
    if analysis.upper().startswith("REJECT"):
        rejects = state.get("ui_rejects", 0) + 1
        reason = analysis.split(":", 1)[-1].strip() or "it does not show a plugin interface"
        if rejects < 2:
            notice = f"That picture can't be used: {reason}. Please attach a screenshot or mockup of a plugin interface."
            return {"ui_image": "", "ui_notice": notice, "ui_rejects": rejects}
        # Second bad picture: carry on without a UI reference rather than loop forever.
        return {"ui_image": "", "ui_notice": "", "ui_rejects": rejects}
    description = f"{state.get('description', '')}\n\nUI design (described from the user's picture):\n{analysis}"
    return {"description": description.strip(), "ui_image": ""}


def route_after_analyze(state: VSTInfo) -> str:
    return "retry" if state.get("ui_notice") else "next"


def route_after_assistant(state: VSTInfo) -> str:
    return "continue" if state["action"] == "continue" else "reply"


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------

def build_graph(checkpointer=None):
    builder = StateGraph(VSTInfo)
    builder.add_node("collect", collect)
    builder.add_node("assistant", assistant)
    builder.add_node("ask_ui", ask_ui)
    builder.add_node("ask_image", ask_image)
    builder.add_node("analyze_ui", analyze_ui)
    builder.add_node("fetch_sample", fetch_sample)
    builder.add_node("retrieve_docs", retrieve_docs)
    builder.add_node("write_code", write_code)
    builder.add_node("save_files", save_files)
    builder.add_node("build_plugin", build_plugin)
    builder.add_node("wait_for_build", wait_for_build)
    builder.add_node("give_up", give_up)
    builder.add_edge(START, "collect")
    builder.add_edge("collect", "assistant")
    builder.add_conditional_edges(
        "assistant",
        route_after_assistant,
        {"reply": "collect", "continue": "ask_ui"},
    )
    builder.add_conditional_edges(
        "ask_ui",
        route_after_ui_question,
        {"yes": "ask_image", "no": "fetch_sample"},
    )
    builder.add_edge("ask_image", "analyze_ui")
    builder.add_conditional_edges(
        "analyze_ui",
        route_after_analyze,
        {"retry": "ask_image", "next": "fetch_sample"},
    )
    builder.add_edge("fetch_sample", "retrieve_docs")
    builder.add_edge("retrieve_docs", "write_code")
    builder.add_edge("write_code", "save_files")
    builder.add_edge("save_files", "build_plugin")
    builder.add_edge("build_plugin", "wait_for_build")
    builder.add_conditional_edges(
        "wait_for_build",
        route_after_build,
        {"done": END, "retry": "retrieve_docs", "give_up": "give_up"},
    )
    builder.add_edge("give_up", END)
    return builder.compile(checkpointer=checkpointer)


# LANGGRAPH STUDIO: langgraph.json points at "main.py:graph". Studio supplies its
# own checkpointer, so none is passed here.
graph = build_graph()


def check_env():
    missing = [k for k in REQUIRED_ENV_VARS if not os.getenv(k)]
    if missing:
        print(f"Missing required .env values: {', '.join(missing)}")
        raise SystemExit(1)


def main():
    check_env()
    app = build_graph(InMemorySaver())
    config = {"configurable": {"thread_id": "cli"}}

    result = app.invoke({"messages": []}, config)
    while result.get("__interrupt__"):
        print(f"\nAI: {result['__interrupt__'][0].value}")
        reply = input("You: ")
        result = app.invoke(Command(resume=reply), config)

    print(f"\nConfirmed description:\n{result['description']}")


if __name__ == "__main__":
    sys.exit(main() or 0)
