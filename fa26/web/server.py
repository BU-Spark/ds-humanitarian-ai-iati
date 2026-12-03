"""IATI Atlas web service: the page, its library data, and the question-answering API.

    conda activate iati
    pip install -r fa26/web/requirements.txt
    python fa26/web/build_site.py                  # regenerate static/data.json from the repository
    python fa26/web/server.py                      # http://127.0.0.1:8080

Endpoints
  GET  /              the page (static/index.html)
  GET  /data.json     library data built by build_site.py
  GET  /api/meta      dataset label, open models and routes, compare view status
  POST /api/ask       {"question": str, "model": "default", "route": "auto", "thread_id": str|null}
                      -> {"answer", "views", "thread": {"id", "turn", "standalone", "rewritten", "options"}}
                      A follow-up (thread_id of an earlier answer) is rewritten into one standalone question first.
  GET  /api/thread/{id}  the turns of a thread, only for the browser session that created it
  GET  /t/{id}, /library, /library/{...}  the page (client-side routes for threads and the library overlay)
  GET  /api/health    liveness

Environment (read by src/ask.py from fa26/.env, never logged or returned):
  NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD, model API keys
  IATI_ASK_MODEL   model for "default" (default anthropic/claude-sonnet-4-6)
  IATI_DATASET_DIR pinned CSV folder with its manifest.json (src/dataset.py); its rows are the
                   evidence ids and it must be the data loaded in Neo4j (/api/meta reports the check; default
                   fa26/benchmark/snapshot)
  IATI_GRAPH_LABEL label shown on the page for that data (default: the manifest's label)
  PORT             listen port (default 8080)
  IATI_BASIC_AUTH  optional "user:password"; when set, every route except /api/health asks for it (browser login)
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import base64
import secrets

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

FA26 = Path(__file__).resolve().parents[1]
WEB = FA26 / "web"
STATIC = WEB / "static"
for p in (WEB, FA26 / "src"):
    sys.path.insert(0, str(p))

from views import build_views  # noqa: E402
from suggest import pick as pick_suggestions  # noqa: E402
from threads import CHANGE_FILLS, CLARIFY_QUESTIONS, REASON_SLOT, ThreadStore, next_missing_slot, confirm_offered, confirm_reply, clarify_options, compose, needs_rewrite, parse_slots, phrase_clarify, rewrite  # noqa: E402

import dataset  # noqa: E402
GRAPH_DIR = dataset.DATASET_DIR                       # IATI_DATASET_DIR, else benchmark/snapshot
def _label() -> str:
    if os.environ.get("IATI_GRAPH_LABEL"):
        return os.environ["IATI_GRAPH_LABEL"]
    try:
        return dataset.read_manifest().get("label") or "pinned dataset"
    except Exception:                 # an unpinned directory (no manifest.json): the page still loads, /api/meta says so
        return "unpinned data"


GRAPH_LABEL = _label()
DEFAULT_MODEL = os.environ.get("IATI_ASK_MODEL", "anthropic/claude-sonnet-4-6")
OPEN_MODELS = ("default",)   # the compare view (other models, other routes) is locked
MAX_QUESTION = 500

app = FastAPI(title="IATI Atlas", docs_url=None, redoc_url=None, openapi_url=None)
_engine = None
_lock = threading.Lock()
_AUTH = os.environ.get("IATI_BASIC_AUTH") or ""


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if not _AUTH or request.url.path == "/api/health":
        return await call_next(request)
    sent = request.headers.get("authorization", "")
    ok = False
    if sent.startswith("Basic "):
        try:
            ok = secrets.compare_digest(base64.b64decode(sent[6:]).decode("utf-8"), _AUTH)
        except Exception:
            ok = False
    if not ok:
        return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="IATI Atlas"'})
    return await call_next(request)


# IATI_HOST=1 (default): turns go through the conversation host (src/host.py); 0 = the older direct path (fallback)
_host = None


def host():
    """One shared conversation host over the shared Engine; its checkpointer keeps each thread's messages."""
    global _host
    eng = engine()
    with _lock:
        if _host is None:
            from host import Host
            _host = Host(eng, dataset_dir=GRAPH_DIR)
            THREADS.on_expire.append(_host.forget)     # an expired or evicted thread's messages are deleted too
        return _host


def host_chat_answer(text: str) -> dict:
    """A turn the host answered in words only (small talk, help, outside the data): no facts, no tool."""
    import secrets as _s
    return {"id": f"H{_s.token_hex(4)}", "status": "abstain", "chat": "host", "facts": {}, "reasons": [],
            "explanation": text, "options": [], "tool": None, "args": {}, "error": None, "checks": [], "frame": None,
            "list_total": None, "no_match": False, "coverage_note": None, "list_truncated": False, "unavailable": None,
            "understood_as": None, "sentence": None, "evidence_count": 0, "model_calls": 1, "retries": 0,
            "tokens": {"in": 0, "out": 0}, "path": "chat"}


def engine():
    """One shared Engine, created on first use so the page loads even when Neo4j or the model is unreachable."""
    global _engine
    with _lock:
        if _engine is None:
            from ask import Engine
            _engine = Engine(model=DEFAULT_MODEL, snapshot_dir=GRAPH_DIR, cache=os.environ.get("IATI_CACHE", "1") == "1",
                             prompt_cache=os.environ.get("IATI_PROMPT_CACHE", "1") == "1")
            try:
                dataset.manifest(GRAPH_DIR)          # a tampered or broken pinned dataset fails closed (review D2)
            except FileNotFoundError:
                pass                                 # an unpinned directory: allowed, /api/meta says so
            try:
                chk = _engine.dataset_check()
            except Exception as e:    # unpinned directory: no manifest to compare with
                chk = {"ok": None, "detail": f"no dataset manifest: {type(e).__name__}"}
            if chk.get("ok") is False:
                print(f"[server] WARNING dataset mismatch: {chk['detail']}", flush=True)
        return _engine


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)
    model: str = "default"
    route: str = "auto"
    thread_id: str | None = Field(default=None, max_length=40)
    confirm_for: str | None = Field(default=None, max_length=40)   # answer id a Yes / Not quite button belongs to


THREADS = ThreadStore()
SESSION_COOKIE = "atlas_sid"


def session_of(request: Request, response: Response) -> str:
    """The browser session id from the httpOnly cookie, created on first use. It never appears in URLs or answers."""
    sid = request.cookies.get(SESSION_COOKIE)
    if not sid or len(sid) > 64:
        sid = secrets.token_urlsafe(18)
        response.set_cookie(SESSION_COOKIE, sid, httponly=True, samesite="lax", secure=request.url.scheme == "https",
                            max_age=60 * 60 * 24 * 7)
    return sid


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/meta")
def meta():
    from ask import ROUTES
    try:
        m = dataset.manifest(GRAPH_DIR)
        info = {"label": GRAPH_LABEL, "activities": m["files"]["nodes_activities.csv"]["rows"], "snapshot_id": m["snapshot_id"],
                "pinned_on": m.get("pinned_on"), "version": m.get("version")}
    except Exception as e:                       # no manifest (an unpinned directory): label and row count only
        rows = sum(1 for _ in (GRAPH_DIR / "nodes_activities.csv").open(encoding="utf-8")) - 1 if (GRAPH_DIR / "nodes_activities.csv").exists() else None
        info = {"label": GRAPH_LABEL, "activities": rows, "snapshot_id": None, "manifest_error": type(e).__name__}
    try:
        info["graph"] = engine().dataset_check()     # does Neo4j hold this dataset (ok True / False / None when down)
    except Exception as e:
        info["graph"] = {"ok": None, "detail": f"not checked: {type(e).__name__}"}
    return {"dataset": info, "models": list(OPEN_MODELS), "routes": list(ROUTES), "compare": {"locked": True}}


@app.post("/api/ask")
def ask(body: AskIn, request: Request, response: Response):
    if body.model not in OPEN_MODELS:
        raise HTTPException(423, f"model {body.model!r} is locked; open models: {list(OPEN_MODELS)}")
    try:
        eng = engine()
    except Exception as e:  # e.g. missing model credentials: log the kind, never the values; the page gets plain words
        print(f"engine unavailable: {type(e).__name__}", flush=True)
        raise HTTPException(503, "The answer service is not available right now. Please try again in a minute.")
    if eng.dataset_check().get("ok") is False:
        # Neo4j holds a different dataset than the evidence rows: answers would cite the wrong rows (review D2)
        raise HTTPException(503, "The data service is being updated. Please try again in a few minutes.")
    sid = session_of(request, response)
    import unicodedata
    question = "".join(c for c in body.question if unicodedata.category(c) != "Cf").strip()   # zero-width marks (W11)
    typed = question                                           # shown in the page as the user wrote it
    if not question:
        raise HTTPException(422, "Please type a question.")
    limit = THREADS.allow_detail(sid)
    if limit == "site":
        raise HTTPException(429, "The demo has reached its hourly limit of questions. Please try again later this hour.")
    if limit:
        raise HTTPException(429, "Too many questions in a short time. Please wait a few minutes and try again.")
    thread = THREADS.get(body.thread_id, sid) if body.thread_id else None
    reset = bool(body.thread_id) and thread is None            # the conversation expired or is unknown (W3)
    if thread is None:
        tid, thread = THREADS.create(sid)
    else:
        tid = body.thread_id
    # chat turns (greetings, confirmations) carry nothing for the rewrite or the question frame
    data_turns = [t for t in thread["turns"] if not t["answer"].get("chat")]
    history = [t["standalone"] for t in data_turns]
    prior_user = [t["question"] for t in data_turns]          # the user's own earlier words (question frame)
    # a reply to "Is this what you were looking for?": a button names the answer it belongs to; a typed reply refers to
    # the last turn only
    target = None
    if body.confirm_for:
        target = next((t for t in thread["turns"] if t["answer"].get("id") == body.confirm_for and t["thread"].get("confirm")), None)
    elif thread["turns"] and thread["turns"][-1]["thread"].get("confirm"):
        target = thread["turns"][-1]
    if target:
        kind = confirm_reply(question)
        if kind and kind[0] in ("yes", "no", "dismiss"):
            return confirm_turn(thread, tid, question, kind[0], target, response)
        if kind:                                               # "not quite, for Mali": the rest is the follow-up
            question = kind[1]
            # the follow-up refines the answer the user rejected, not whatever came last (W9)
            history = [t["standalone"] for t in data_turns if t is not target] + [target["standalone"]]
    standalone, rw_usage = question, {"in": 0, "out": 0}
    if os.environ.get("IATI_HOST", "1") == "1":
        return host_turn(eng, thread, tid, question, typed, reset, response)
    last = thread["turns"][-1] if thread["turns"] else None
    slots = composed = None
    if last and last["answer"].get("status") == "clarify":
        asked = [REASON_SLOT[r] for r in last["answer"].get("reasons") or [] if r in REASON_SLOT]
        if asked:   # a detail given earlier in this clarify may also be corrected ("In GBP" after "In USD")
            asked += [k for k in (thread.get("slots") or {}) if k not in asked]
        slots = parse_slots(question, asked) if asked else None
    with THREADS._lock:  # one request at a time changes a thread's clarify state
        if slots:        # an answer to the clarify: merged by rule into the question being clarified (no model rewrite)
            base = thread.get("base") or last["standalone"]
            merged = {**thread.get("slots", {}), **slots}
            composed = compose(base, merged)
        if composed:
            thread["base"], thread["slots"] = base, merged
            standalone = composed
        else:            # a new subject, or a slot that cannot be placed: the earlier clarify state no longer applies
            thread["base"], thread["slots"] = None, {}
    if not composed and history and needs_rewrite(question):
        try:
            standalone, rw_usage = rewrite(eng.llm, history, question)
        except Exception:      # the rewrite is a convenience: on failure the follow-up is asked as typed
            standalone = question
    try:
        # the engine answers the standalone question, but frames it from the user's own words (never the rewrite)
        after_clarify = bool(thread["turns"]) and thread["turns"][-1]["answer"].get("status") == "clarify"
        # a slot turn is framed from the composed question (built by rule from the user's own answers, never by the model),
        # so the plan check sees every detail given so far, not only the newest one
        answer = eng.ask(standalone, route=body.route, frame_text=composed or question, prior_texts=prior_user,
                         after_clarify=after_clarify)
    except ValueError as e:
        raise HTTPException(423, str(e))
    answer["question"] = typed
    answer["standalone"] = standalone
    answer["tokens"] = {k: answer.get("tokens", {}).get(k, 0) + rw_usage[k] for k in ("in", "out")}
    rows = eng.evidence_rows(answer, limit=None)
    views = build_views(answer, rows, eng._table)
    answer["labels"] = fact_labels(answer)                         # readable names for fact keys (W5)
    answer["facts"] = {k: {"value": f["value"], "evidence_n": len(f["evidence"])} for k, f in answer["facts"].items()}
    answer.pop("exec_params", None)                               # internal Cypher parameters never go to the page (E6)
    if answer.get("unavailable"):                                 # outage details stay in the server log (W7)
        answer["error"], answer["checks"] = None, []
    meta = {"id": tid, "standalone": standalone, "rewritten": standalone != question, "options": clarify_options(answer),
            "reset": reset}
    if answer.get("chat"):                        # greeting / help / off-topic: example questions as buttons
        meta["options"] = [o for o in answer.get("options") or [] if isinstance(o, str)][:4]
    if answer.get("status") == "clarify":        # a question to the user; the engine's own wording stays under Details
        answer["detail"] = answer.get("explanation")
        nxt = next_missing_slot(answer.get("reasons"), thread.get("slots") or {})
        if nxt:                                  # never ask again for a detail the user already gave (W4)
            given = ", ".join(f"{k} {v}" for k, v in (thread.get("slots") or {}).items())
            answer["reasons"] = [nxt]
            meta["options"] = clarify_options(answer)
            answer["explanation"] = f"Noted ({given}). {CLARIFY_QUESTIONS[nxt]}"
        else:
            answer["explanation"] = phrase_clarify(answer, meta["options"])
    meta["suggestions"] = pick_suggestions(answer, standalone)     # pre-run follow-ups (scripts/build_suggestions.py)
    meta["confirm"] = confirm_offered(answer)                     # "Is this what you were looking for?" under the answer
    with THREADS._lock:
        thread["n"] = thread.get("n", len(thread["turns"])) + 1
        meta["turn"] = thread["n"]
    out = {"answer": answer, "views": views, "thread": meta}
    THREADS.add_turn(thread, {"question": question, "standalone": standalone, **out})
    return JSONResponse(out, headers={k: v for k, v in response.headers.items() if k.lower() == "set-cookie"})


def host_turn(eng, thread, tid, question, typed, reset, response):
    """One turn through the conversation host: the host talks, asks back and rewrites follow-ups; every figure comes
    from ask_data (the pipeline) and is rendered from its own result; the host's words pass the number guard."""
    try:
        res = host().turn(tid, question)
    except Exception as e:          # the host model did not answer: the same plain outage words as the engine uses
        print(f"host unavailable: {type(e).__name__}: {str(e)[:200]}", flush=True)
        from ask import SERVICE_UNAVAILABLE_TEXT
        res = {"reply": "", "answer": {**host_chat_answer(SERVICE_UNAVAILABLE_TEXT), "chat": None, "status": "answer",
                                       "unavailable": "service"}, "tools": [], "checks": []}
    answer = res["answer"] or host_chat_answer(res["reply"])
    asked = [a for t, a in res["tools"] if t == "ask_data"]
    standalone = asked[-1]["question"] if asked else question
    answer["question"] = typed
    answer["standalone"] = standalone
    answer["host_text"] = res["reply"] if res["answer"] else None       # chat turns carry the words as the explanation
    answer["checks"] = list(answer.get("checks") or []) + res["checks"]
    rows = eng.evidence_rows(answer, limit=None) if answer.get("facts") else []
    views = build_views(answer, rows, eng._table)
    answer["labels"] = fact_labels(answer)
    answer["facts"] = {k: {"value": f["value"], "evidence_n": len(f["evidence"])} for k, f in (answer.get("facts") or {}).items()}
    answer.pop("exec_params", None)
    if answer.get("unavailable"):
        answer["error"], answer["checks"] = None, []
    meta = {"id": tid, "standalone": standalone, "rewritten": standalone != question, "options": [], "reset": reset,
            "host": True}
    if res["answer"] and answer.get("status") != "answer":   # the host words it; the pipeline's own text goes to Details
        answer["detail"] = answer.get("explanation")
    if answer.get("status") == "clarify":        # the host asked in its own words; the buttons come from the tool
        meta["options"] = clarify_options(answer)
    meta["suggestions"] = pick_suggestions(answer, standalone) if answer.get("facts") else []
    if res.get("alt"):                          # a changed country or publisher: "compare both" is one click away
        meta["suggestions"] = [res["alt"]] + [x for x in meta["suggestions"] if x != res["alt"]][:3]
    meta["confirm"] = confirm_offered(answer)
    with THREADS._lock:
        thread["n"] = thread.get("n", len(thread["turns"])) + 1
        meta["turn"] = thread["n"]
    out = {"answer": answer, "views": views, "thread": meta}
    THREADS.add_turn(thread, {"question": question, "standalone": standalone, **out})
    return JSONResponse(out, headers={k: v for k, v in response.headers.items() if k.lower() == "set-cookie"})


def fact_labels(answer: dict) -> dict:
    """Readable labels for fact keys: publisher slugs as names, 'name:X' refs without the prefix, organisation refs by
    the names the retrieval tool resolved, and a '[CUR]' suffix kept as the currency (review W5)."""
    import re as _re
    from tools.qframe import PUBLISHER_NAMES
    names = dict(((answer.get("exec_params") or {}).get("names")) or {})
    out = {}
    for k in answer.get("facts") or {}:
        m = _re.match(r"^(.*?)\s\[([A-Z]{3})\]$", str(k))
        base, cur = (m.group(1), m.group(2)) if m else (str(k), None)
        label = PUBLISHER_NAMES.get(base) or names.get(base) or (base[5:] if base.startswith("name:") else None)
        if label or cur:
            out[k] = (label or base) + (f" ({cur})" if cur else "")
    return out


def confirm_turn(thread, tid, question, kind, answered, response):
    """Yes: the page opens the full dashboard of the answered turn. No: ask what should change (fill-in buttons).
    No engine call; the turn is stored like any other so the thread replays it."""
    a0 = answered["answer"]
    if kind == "yes":
        text = f"Opening the full dashboard for: {answered.get('standalone') or a0.get('question')}"
        meta_extra = {"action": {"open_dashboard": a0.get("id")}}
    elif kind == "dismiss":
        text = "All right. Ask another question whenever you like."
        meta_extra = {}
    else:
        text = ("What should change? Pick one below and finish the sentence, or type it, for example: "
                "and in Mali, and for Oxfam GB, in 2021.")
        meta_extra = {"fills": CHANGE_FILLS}
    with THREADS._lock:
        thread["n"] = thread.get("n", len(thread["turns"])) + 1     # turn numbers keep counting after old turns are dropped
        n = thread["n"]
    answer = {"id": f"CF{n}", "question": question, "standalone": question, "status": "abstain",
              "chat": f"confirm_{kind}", "facts": {}, "reasons": [], "explanation": text, "options": [], "model_calls": 0}
    meta = {"id": tid, "standalone": question, "rewritten": False, "options": [], "turn": n, **meta_extra}
    out = {"answer": answer, "views": {}, "thread": meta}
    THREADS.add_turn(thread, {"question": question, "standalone": question, **out})
    return JSONResponse(out, headers={k: v for k, v in response.headers.items() if k.lower() == "set-cookie"})


@app.get("/api/thread/{thread_id}")
def get_thread(thread_id: str, request: Request, response: Response):
    t = THREADS.get(thread_id, session_of(request, response))
    if t is None:
        raise HTTPException(404, "thread not found")
    return {"id": thread_id, "turns": [{"answer": x["answer"], "views": x["views"], "thread": x["thread"]} for x in t["turns"]]}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/t/{thread_id}")
@app.get("/t/{thread_id}/d/{rest}")
@app.get("/library")
@app.get("/library/{rest:path}")
def client_route(thread_id: str = "", rest: str = ""):
    """Deep links are client-side routes: serve the page, the script reads the path (constraint NAV-4)."""
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")


if __name__ == "__main__":
    import uvicorn
    # behind Railway's proxy: trust X-Forwarded-Proto so the session cookie is Secure on HTTPS (review W8)
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8080")),
                proxy_headers=True, forwarded_allow_ips="*")
