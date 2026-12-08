"""Turn type before the question frame (step 4, 2026-12-01): greetings, thanks, goodbyes and questions about the
assistant itself get a short fixed reply with example questions; everything else goes to the data pipeline unchanged.

Rules, not a model: a turn is non-data only when the WHOLE utterance (after normalisation) matches one of the patterns
below. A turn that names a country, organisation, year, currency, sector or SDG is never non-data, whatever its wording
("What can WFP fund in Haiti?" is a data question). The planner remains the fallback: when it abstains on a turn with
no structured span, no data intent and no abstain-family wording, the page shows the same friendly reply
(see off_topic_reply), and the planner's reason stays under Details.
"""
from __future__ import annotations

import re

from tools import qframe

_POLITE = r"(?:\s*(?:please|pls|plz|thanks|thank you))?"
_TAIL = r"[\s!?.,~:)]*"

GREETING = re.compile(
    r"^(?:(?:hi|hello|hey|hiya|howdy|yo|sup|greetings|good (?:morning|afternoon|evening|day)|morning|evening|"
    r"bonjour|salut|bonsoir|coucou|hola|buenas|buenos dias|buenas tardes|buenas noches)"
    r"(?:\s+(?:there|all|everyone|team|bot|claude|atlas))?[\s!.,]*)?"
    r"(?:(?:how are (?:you|u|things)(?: doing| today)?|how(?: i|')?s it going|how is it going|how do you do|"
    r"what'?s up|whats up|wassup|nice to meet you|comment (?:ca|ça) va|ca va|ça va|como estas|que tal)"
    r"(?:\s+(?:today|doing))?)?" + _TAIL + "$")
THANKS = re.compile(
    r"^(?:ok(?:ay)?|k|kk|yes|yeah|yep|yup|cool|great|nice|perfect|awesome|got it|understood|sounds good|alright|all right|fine|sure|"
    r"thanks|thank you|thank u|thanku|thx|ty|tysm|cheers(?: mate)?|much appreciated|appreciated|lol|haha|merci(?: beaucoup)?|gracias|muchas gracias)"
    r"(?:[\s,!.]+(?:so much|very much|a lot|again|for (?:the|your) help|for that|that helps|thanks|thank you|thx|"
    r"great|cool|perfect|got it))*" + _TAIL + "$")
GOODBYE = re.compile(r"^(?:bye|goodbye|good bye|see (?:you|ya)(?: later)?|cya|later|ciao|au revoir|adios|adiós|"
                     r"that'?s all|that is all|nothing else|i'?m done|done)(?:[\s,!.]+(?:thanks|thank you|for now))*" + _TAIL + "$")
HELP = re.compile(
    r"^(?:help(?: me)?|\?|menu|examples?|show (?:me )?(?:some )?examples?|give me (?:some )?examples?|"
    r"(?:so |ok(?:ay)? |and )?(?:what|which) (?:kinds?|sorts?|types?) of (?:questions?|things|stuff) (?:can|could|should|may|do) i (?:ask|try)"
    r"(?: (?:you|here|about|this))*|"
    r"(?:what|which) (?:questions?|things) (?:can|could|should|may) i (?:ask|try)(?: (?:you|here))?|"
    r"(?:what|how) can (?:i|you) (?:ask|do|help(?: me)?(?: with)?|answer)(?: (?:here|for me|you|with this))*|"
    r"what (?:do|can) you (?:do|know|answer|cover)|what are you(?: able to do)?|who are you|who (?:made|built|created) you|what is this|"
    r"what(?: i|')?s this(?: (?:site|page|tool|app|thing|about))*|what is this (?:site|page|tool|app|thing)(?: (?:for|about))?|"
    r"what does this (?:site|page|tool|app|thing) do|how (?:do|does) (?:this|it|i use this|you) work|how do i use (?:this|it|you)|"
    r"how can you help(?: me)?|can you help(?: me)?|what data do you have|what (?:data|information) (?:is|do you have) (?:here|available|in here)|"
    r"what is in (?:the|this) (?:data|dataset|database)|what'?s in (?:the|this) (?:data|dataset|database)|"
    r"que puis-je (?:demander|faire)|qu'?est-ce que (?:je peux demander|tu peux faire|c'est)|aide|"
    r"que puedo preguntar|que puedes hacer|ayuda)" + _POLITE + _TAIL + "$")

KINDS = (("greeting", GREETING), ("thanks", THANKS), ("goodbye", GOODBYE), ("help", HELP))

EXAMPLES = ["How many activities does each publisher have?",
            "How many activities target Somalia?",
            "Which organisations work with both Oxfam GB and WFP?",
            "List WFP activities that mention school meals in Haiti"]

def _scope_words():
    """'Oxfam GB, Oxfam America and WFP' and '13 hunger-hotspot countries', from the dataset manifest (src/dataset.py)
    so the greeting never names a scope the data does not have; the fixed words are a fallback for a checkout
    without a pinned dataset."""
    try:
        import dataset
        return dataset.publishers_phrase(), dataset.countries_phrase()
    except Exception:
        return "Oxfam GB, Oxfam America and WFP", "hunger-hotspot countries"


def _replies():
    pubs, where = _scope_words()
    return {
        "greeting": f"Hello. I answer questions about a pinned set of IATI aid data: hunger-related activities of {pubs} "
                    f"in {where}, with their organisations, countries, sectors, budgets and transactions. Every number "
                    "I give is checked against the source rows. What would you like to know?",
        "thanks": "You are welcome. Is there anything else you would like to know about the data?",
        "goodbye": "Goodbye. You can come back and ask a new question at any time.",
        "help": f"I answer questions about a pinned set of IATI aid data: hunger-related activities of {pubs} in {where}. "
                "You can ask for counts, lists and money totals by organisation, country, sector, SDG, status or year, "
                "and search activity descriptions by keyword. I cannot judge impact or outcomes, and I ask back when a "
                "question is ambiguous. Which of these would you like to try?",
        "off_topic": "That is outside what I can help with here. I only answer questions about the IATI aid data in this "
                     f"dataset ({pubs} activities in {where}). Would you like to try one of these?",
    }


REPLIES = _replies()

def norm(text: str) -> str:
    """Lower case, accents removed, apostrophes dropped ("what's" -> "whats"), spaces collapsed."""
    import unicodedata
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[‘’'`]", "", t)
    t = re.sub(r"[¿¡]", "", t)            # Spanish opening marks
    return re.sub(r"\s+", " ", t).strip()


def _spans(text: str) -> list:
    try:
        return qframe.frame(text)["structured_spans"]
    except Exception:
        return [{"kind": "unknown"}]      # fail safe: when the frame cannot decide, the turn is treated as data


def classify(text: str):
    """'greeting' | 'thanks' | 'goodbye' | 'help' | None (a data turn). A turn naming any structured value is data."""
    t = norm(text)
    if not t or len(t) > 120:
        return None
    found = set()
    for kind, rx in KINDS:                       # the whole turn as one unit
        if rx.match(t):
            found.add(kind)
    if not found:                                # or every clause is itself a chat unit ("Thanks, bye!", "Hi! What can you do?")
        clauses = [c.strip() for c in re.split(r"[,.!?;:]+|\s+(?:and|et|y)\s+", t) if c.strip()]
        kinds = [next((k for k, rx in KINDS if rx.match(c)), None) for c in clauses]
        if not clauses or None in kinds:
            return None
        found = set(kinds)
    if _spans(text):
        return None
    return next(k for k in ("help", "goodbye", "thanks", "greeting") if k in found)


def mention_reply(spans: list) -> dict | None:
    """A small-talk or 'do you know X' turn that names a country or publisher of this dataset (2026-12-03, live: "Can I
    ask something about Haiti?" got a bare abstain): say that X is in the data, with its count from the manifest, and
    offer questions about X. Fixed text; None when no such span."""
    try:
        import dataset
        sc = dataset.scope()
    except Exception:
        return None
    for s in spans or []:
        if s.get("kind") == "country" and s.get("value") in sc["countries"]:
            c = sc["countries"][s["value"]]
            return {"chat": "mention", "options": [f"How many activities target {c['name']}?",
                                                    f"Which organisations fund activities in {c['name']}?",
                                                    f"List WFP activities in {c['name']}"],
                    "explanation": f"Yes. {c['name']} is one of the {len(sc['countries'])} hunger-hotspot countries in this "
                                   f"dataset, with {c['activities']} activities. I can answer questions about the aid data "
                                   f"for {c['name']}, for example:"}
        if s.get("kind") == "publisher" and s.get("value") in sc["publishers"]:
            p = sc["publishers"][s["value"]]
            return {"chat": "mention", "options": [f"How many activities does {p['short']} have per country?",
                                                    f"Who funds {p['short']} activities?",
                                                    f"List {p['short']} activities in Somalia"],
                    "explanation": f"Yes. {p['short']} is one of the publishers in this dataset, with {p['activities']} "
                                   f"activities. I can answer questions about its aid data, for example:"}
    return None


def reply(kind: str) -> dict:
    return {"chat": kind, "explanation": REPLIES[kind], "options": [] if kind in ("goodbye", "thanks") else list(EXAMPLES)}


OFF_TOPIC_REASONS = {"NEEDS_DATA_MISSING"}        # outcomes, coverage, misuse ... keep their own wording
_ABOUT_THE_DATA = re.compile(r"\b(data|dataset|database|source|sources|reliable|accurate|accuracy|export|csv|excel|download|"
                             r"update|updated|iati|snapshot|graph|evidence|why)\b")


def off_topic(texts: list, reasons: list, frames: list) -> bool:
    """The planner abstained; show the friendly off-topic wording only when it is the first turn of a thread, the
    reason is a plain 'not about the data' one, no text mentions the data itself, and every frame is empty of data."""
    if not set(reasons or []) <= OFF_TOPIC_REASONS:
        return False
    if any(_ABOUT_THE_DATA.search(norm(t)) for t in texts):
        return False
    return all(is_off_topic_abstain(f) for f in frames)


def is_off_topic_abstain(frame: dict | None) -> bool:
    """A planner abstain is shown as the friendly off-topic reply only when the user's own words carry nothing of the
    data: no structured span, no aggregate or list intent, no abstain-family wording, no vague period. Only the
    wording changes (friendly text, example buttons); status and reason stay as the planner set them."""
    if not frame:
        return False
    return (not frame.get("structured_spans") and frame.get("intent") == "lookup" and not frame.get("defer")
            and not frame.get("vague_period"))
