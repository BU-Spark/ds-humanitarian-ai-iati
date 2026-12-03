# Host follow-ups and memory (2026-12-03)

Decided with George on 2026-12-03. Code: `src/host.py`, `web/threads.py`. Tests: `tests/test_step13_followup.py`.

## Follow-ups

- HF-1. A message that is only a detail of the previous data question ("expenditure", "In USD", "Mali?", "and for WFP",
  "2022", "also Mali", "Across all dates") always reruns ask_data. It is found by rule (qframe spans, nothing else left).
  A question about the previous answer ("is that USD?") or a negation ("not 2020") is not a detail.
- HF-2. When the detail can be placed in the previous question by rule, the tool call is made by rule and the host
  model only writes the reply (no extra latency). Otherwise the host model is called with ask_data forced.
- HF-3. A changed country or publisher replaces the old one; "compare both" is offered as the first suggestion.
  "also" / "too" / "plus" / "compare" adds instead of replacing.
- HF-4. The last data question is given to the host every turn (LastDataQuestion), so its conditions survive the
  message window. A turn without a data question clears it: a bare detail after small talk is not a follow-up.
- HF-5. The same clarify twice in a row stops the forcing; the host then says in words what it needs.
- HF-6. A comparison or trend in the host's words ("the most", "increased") is never refused. Without a tool result of
  this turn that has several figures, the draft is dropped and the host is sent back once with ask_data forced. Only
  if it is still unsupported, the tool's own sentence is shown. Questions and examples the host offers are not checked.
- Known limits: details the qframe lexicon does not know (most sector names, other languages) go to the host model
  without forcing; the comparison check reads English words only.

## Memory

- HM-1. DATABASE_URL set (Railway: `${{Postgres.DATABASE_URL}}` on the web service): the host's messages
  (PostgresSaver) and the threads (table atlas_threads) are kept in Postgres and survive a redeploy. Not set: memory
  only, as before.
- HM-2. Keyed by thread_id; a thread is returned only to the browser session (cookie atlas_sid) that created it.
- HM-3. At most STORE_MESSAGES (48) messages are stored per thread, cut at a user message; the host sees the last 24.
- HM-4. A thread unused for 24 hours, or evicted (per-session or global limit), is deleted from memory, from
  atlas_threads and from the checkpointer.
- HM-5. Stored: the conversation text and the answers shown. No account, no personal data beyond what the user typed.
