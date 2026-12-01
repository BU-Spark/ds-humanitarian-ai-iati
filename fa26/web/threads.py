"""Conversation threads for the web service: follow-up questions, rewritten into one standalone question.

A thread belongs to one browser session (an httpOnly cookie holding an opaque random id). URLs carry only the
thread id, which is also random; a thread is returned only to the session that created it (constraint NAV-4).

Every turn is still answered by the unchanged engine on ONE standalone question:
  turn 1  "How much did Oxfam America spend in USD?"            -> asked as is
  turn 2  "and for WFP?"                                         -> rewritten to "How much did WFP spend in USD?"
The rewrite is a single extra model call, made only from turn 2 on. Its output is shown to the user
("Understood as ..."), so a wrong rewrite is visible instead of silently changing the answer.

Storage is in memory: run ONE instance (Fly: fly scale count 1; Railway: one replica). A restart forgets threads.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from collections import OrderedDict

MAX_THREADS = 500          # least recently used threads are dropped beyond this
MAX_TURNS = 12             # turns kept per thread; older ones are dropped
HISTORY_FOR_REWRITE = 3    # standalone questions passed to the rewrite

REWRITE_SYSTEM = """You rewrite an elliptical follow-up into ONE standalone question about IATI humanitarian aid data.
Fill in ONLY what the follow-up leaves out through a pronoun or ellipsis ("they", "and for WFP?", "what about 2021?",
"I mean expenditure"), taking it from the most recent earlier question. Keep every detail the follow-up states.
Never resolve an ambiguous name (for example "Oxfam" stays "Oxfam"), never add a money measure, currency or period that
the follow-up does not imply, never answer. If the follow-up names its own subject, return it EXACTLY unchanged.
If the follow-up answers a clarifying question (for example "I mean Oxfam GB" or "expenditure"), merge it into the
earlier question it answers. Reply with JSON only: {"standalone": "..."}"""

# Only follow-ups that lean on an earlier turn are rewritten; a question that stands on its own is asked as typed.
# This is a fixed rule, not a model judgement: the rewrite must never remove an ambiguity the engine should ask about.
_LEAD = re.compile(r"^\s*(and|but|also|what about|how about|same|only|just|i mean|in|for|from|during|by|compare|vs\.?|versus|then)\b", re.I)
_PRON = re.compile(r"\b(they|them|their|theirs|it|its|that one|those|these|the same|this one|that)\b", re.I)


def needs_rewrite(follow_up: str) -> bool:
    q = follow_up.strip()
    return bool(_LEAD.match(q) or _PRON.search(q) or len(q.split()) <= 3)

# Options shown as buttons when the engine asks back. Tapping one sends it as the next turn,
# and the rewrite merges it into the earlier question.
CLARIFY_OPTIONS = {
    "funding_scope": ["I mean expenditure", "I mean disbursements", "I mean commitments", "I mean incoming funds"],
    "FUNDING_DEFINITION_REQUIRED": ["I mean expenditure", "I mean disbursements", "I mean commitments", "I mean incoming funds"],
    "CURRENCY_BASIS_REQUIRED": ["In USD", "In GBP"],
    "organisation_scope": [],          # resolver candidates are used instead; a fixed list could name the wrong organisation
    "country_scope": [],
    "topic_scope": [],                 # options come from the engine (answer.options / "candidates:")
    "PERIOD_REQUIRED": ["Across all dates", "In 2020", "In 2021"],
}


PUBLISHER_NAMES = ("Oxfam GB", "Oxfam America", "WFP")


def clarify_options(answer: dict) -> list[str]:
    """Candidate names from the resolver first (they are exact), then publishers the engine itself named as the
    possible meanings, then the fixed options for the reason codes."""
    if answer.get("status") != "clarify":
        return []
    out, expl = [], answer.get("explanation") or ""
    out += [o for o in (answer.get("options") or []) if isinstance(o, str) and o.strip()][:5]   # engine options (topic_scope)
    m = re.search(r"candidates:\s*(.+)$", expl)
    if m:
        out += [c.strip() for c in m.group(1).split(",") if c.strip() and c.strip() not in out][:5]
    if "organisation_scope" in (answer.get("reasons") or []):
        out += [f"I mean {n}" for n in PUBLISHER_NAMES if n.lower() in expl.lower()]
    for r in answer.get("reasons") or []:
        out += [o for o in CLARIFY_OPTIONS.get(r, []) if o not in out]
    return out[:6]


def rewrite(llm, history: list[str], follow_up: str) -> tuple[str, dict]:
    """(standalone question, usage). Falls back to the follow-up itself if the model reply is unusable."""
    from langchain_core.messages import HumanMessage, SystemMessage
    prior = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(history[-HISTORY_FOR_REWRITE:]))
    out = llm.invoke([SystemMessage(content=REWRITE_SYSTEM),
                      HumanMessage(content=f"Earlier questions:\n{prior}\n\nFollow-up: {follow_up}")])
    text = out.content if isinstance(out.content, str) else "".join(b.get("text", "") for b in out.content if isinstance(b, dict))
    um = getattr(out, "usage_metadata", None) or {}
    usage = {"in": int(um.get("input_tokens") or 0), "out": int(um.get("output_tokens") or 0)}
    try:
        q = json.loads(re.search(r"\{.*\}", text, re.S).group(0)).get("standalone", "").strip()
    except Exception:
        q = ""
    return (q if 3 <= len(q) <= 500 else follow_up), usage


class ThreadStore:
    def __init__(self, max_threads: int = MAX_THREADS):
        self._t: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.Lock()
        self.max_threads = max_threads

    @staticmethod
    def new_id() -> str:
        return secrets.token_urlsafe(9)

    def get(self, thread_id: str | None, session: str) -> dict | None:
        with self._lock:
            t = self._t.get(thread_id or "")
            if t is None or not secrets.compare_digest(t["session"], session):
                return None
            self._t.move_to_end(thread_id)
            return t

    def create(self, session: str) -> tuple[str, dict]:
        tid = self.new_id()
        t = {"session": session, "created": time.time(), "turns": []}
        with self._lock:
            self._t[tid] = t
            while len(self._t) > self.max_threads:
                self._t.popitem(last=False)
        return tid, t

    def add_turn(self, t: dict, turn: dict) -> int:
        with self._lock:
            t["turns"].append(turn)
            del t["turns"][:-MAX_TURNS]
            return len(t["turns"])


__all__ = ["ThreadStore", "rewrite", "needs_rewrite", "clarify_options", "REWRITE_SYSTEM", "CLARIFY_OPTIONS"]
