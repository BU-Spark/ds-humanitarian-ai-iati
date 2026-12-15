"""One plain sentence for an answer (step 5, 2026-12-01), built only from what the engine already verified: the plan in
words (qframe.render_plan) and the facts. No model writes it, so it can hold no number the facts do not hold.

Conservative on purpose: when the plan cannot be put in words (free Cypher, an argument the plan line does not know,
tools whose plan line leaves out the measure), or when a fact cannot be stated plainly (a missing date, an amount with no
known currency), there is NO sentence and the page shows the fact rows only.

Number lock (lock_ok): outside the plan phrase, every number in the sentence is a fact value, a number inside a fact
key, the number of facts, or the list total. Values are never rounded or converted.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from tools import qframe

_KEY_CUR = re.compile(r"\s*\[([A-Z]{3})\]$")
MONEY_TOOLS = {"transaction_total", "rt_transaction_totals", "budget_total", "funding_over_time", "rt_funding_over_time",
               "top_funders", "rt_top_funders"}
NO_SENTENCE = {"top_funders", "rt_top_funders", "free_cypher"}     # plan line drops the measure, or there is no plan line
SERIES = {"funding_over_time", "rt_funding_over_time"}
LIST_TOOLS = {"kb_search", "rt_activities"}


def fmt(v) -> str:
    """'3130143643.75' -> '3,130,143,643.75'; '65' -> '65'; non-numbers unchanged. Digits are never rounded."""
    s = str(v)
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return s
    neg = s.startswith("-") and Decimal(s) != 0
    whole, _, frac = s.lstrip("-").partition(".")
    return ("-" if neg else "") + f"{int(whole):,}" + (f".{frac}" if frac else "")


def _phrase(tool, args) -> str | None:
    line = qframe.render_plan(tool, args)
    if not line:
        return None
    head, _, rest = line.partition(": ")
    return (head[0].lower() + head[1:] + (" " + rest.replace(", ", " ") if rest else "")).strip()


def _split_key(key: str):
    """'GB-GOV-1 [USD]' -> ('GB-GOV-1', 'USD'); 'total' -> ('total', '')."""
    m = _KEY_CUR.search(key)
    return (key[:m.start()], m.group(1)) if m else (key, "")


def _name(key: str) -> str:
    return qframe.PUBLISHER_NAMES.get(key, key)


def _readable(key: str) -> bool:
    return bool(re.search(r"[A-Za-z]{2}", key)) and not re.search(r"[:_]", key)


def _num(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


def sentence(tool, args, facts: dict, list_total=None, truncated: bool = False) -> str | None:
    """The sentence, or None (see the module note for when there is none)."""
    if not facts or tool in NO_SENTENCE:
        return None
    ph = _phrase(tool, args)
    if not ph:
        return None
    items = list(facts.items())
    arg_cur = str((args or {}).get("currency") or "").upper()
    if tool in LIST_TOOLS:
        n = len(items)
        if tool == "kb_search" and list_total is not None:
            t = int(list_total)
            if t >= n:
                return f"{t:,} {'activity matches' if t == 1 else 'activities match'} the {ph}; the list below shows {n}."
            # the ranked list also holds activities that match only part of the query
            return (f"{t:,} {'activity mentions' if t == 1 else 'activities mention'} every part of the {ph}; "
                    f"the list below shows the {n} closest matches.")
        if truncated:      # the tool's row limit was reached: more may match (review E10)
            return f"The list below shows the first {n} activities for the {ph}; more may match, so narrow the question to see them all."
        return f"The list below shows {n} {'activity' if n == 1 else 'activities'} for the {ph}."
    money = tool in MONEY_TOOLS
    if len(items) == 1:
        key, f = items[0]
        val = f.get("value")
        if val in (None, "", "None"):
            return None
        name, kcur = _split_key(key)
        cur = kcur or (arg_cur if money and re.fullmatch(r"[A-Z]{3}", arg_cur) else "")
        if money and not cur:
            return None                                   # an amount is never stated without its currency
        unit = f" {cur}" if cur and f"in {cur}" not in ph else ""
        if name in ("count", "total", "date"):
            if re.match(r"(count|total|latest|earliest|number) ", ph):
                return f"The {ph} is {fmt(val)}{unit}."
            return f"{ph[0].upper() + ph[1:]}: {fmt(val)}{unit}."
        if name not in qframe.PUBLISHER_NAMES:       # an identifier key (organisation ref, code): what the value
            return None                              # measures for it is not in the plan line, so no sentence
        return f"{ph[0].upper() + ph[1:]}: {_name(name)} with {fmt(val)}{unit}."
    curs = {_split_key(k)[1] for k, _f in items}
    if money and (len(curs) > 1 or (curs == {""} and not re.fullmatch(r"[A-Z]{3}", arg_cur))):
        return (f"{len(items)} results for {ph}; the amounts are in more than one currency or have no stated currency, "
                f"so they are listed without comparison.")
    nums = [(_num(f.get("value")), k) for k, f in items]
    if tool in SERIES or any(n is None for n, _k in nums):
        return f"{len(items)} results for {ph}."
    top = max(n for n, _k in nums)
    tops = [k for n, k in nums if n == top]
    topv = next(f.get("value") for k, f in items if k == tops[0])
    cur = next(iter(curs)) or (arg_cur if money else "")
    unit = f" {cur}" if cur and f"in {cur}" not in ph else ""
    if len(tops) > 1 or not _readable(_name(_split_key(tops[0])[0])):
        return (f"{len(items)} results for {ph}; the largest value is {fmt(topv)}{unit}"
                + (f", shared by {len(tops)} results." if len(tops) > 1 else "."))
    return f"{len(items)} results for {ph}; the largest is {_name(_split_key(tops[0])[0])} with {fmt(topv)}{unit}."


def numbers(text: str) -> list[str]:
    """Numbers in a text, thousands separators removed; an ISO date counts as one number."""
    return [m.replace(",", "") for m in re.findall(r"\d{4}-\d{2}-\d{2}|-?\d[\d,]*(?:\.\d+)?", text or "")]


def _canon(x: str):
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x):
        return x
    try:
        return Decimal(x).normalize()
    except (InvalidOperation, ValueError):
        return x


def lock_ok(text: str, tool, args, facts, list_total=None) -> bool:
    """Outside the plan phrase, every number in the text equals (by value) a fact value, a number in a fact key, the
    fact count or the list total."""
    if not text:
        return True
    ph = _phrase(tool, args) or ""
    rest = re.sub(re.escape(ph), " ", text, flags=re.I) if ph else text
    allowed = {str(f.get("value")) for f in facts.values()} | {str(len(facts))}
    allowed |= set(numbers(" ".join(str(k) for k in facts)))
    if list_total is not None:
        allowed.add(str(list_total))
    allowed = {_canon(a) for a in allowed}
    return all(_canon(n) in allowed for n in numbers(rest))
