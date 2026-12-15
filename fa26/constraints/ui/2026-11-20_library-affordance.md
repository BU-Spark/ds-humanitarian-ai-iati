# Stations with and without a library (agreed 2026-11-20)

| Id | Rule | Status | Enforced by |
|---|---|---|---|
| LIB-1 | A station or guard that opens a library: solid ring, corner badge, pointer cursor, lifts on hover, is a focusable button (`role=button`, `tabindex=0`, Enter opens). | agreed | planned check |
| LIB-2 | A step-only station (Question, Rewrite, Cache, Summarize, Cannot answer): thin ring, no badge, default cursor, not in tab order; hover shows a note card of at most two sentences. | agreed | planned check: no pointer cursor, not focusable, no badge |
| LIB-3 | Exits (Clarify, Abstain, Cannot answer) are dashed rings; guards are diamonds. A legend on the map names all four kinds. | agreed | review |
| LIB-4 | Every library is generated from the same registry the engine runs on (templates, metrics, guards, clarify rules, examples, Pydantic schemas via `model_json_schema()`), never hand-written copy. | agreed | `build_site.py` |
