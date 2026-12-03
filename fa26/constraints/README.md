# Constraints

Rules the product must keep. Each file is one partition topic, named `<YYYY-MM-DD>_<topic>.md` (the date it was agreed). A later change adds a new dated file that says which rules it replaces; old files stay for history.

Each rule has an id (`UI-3`, `NAV-2`, ...), a status, and how it is enforced.

- **Status:** `enforced` (an automated check fails when it is broken), `agreed` (design decided, not built yet), `manual` (reviewed by eye).
- **Before any change:** read the partition it touches. A change that breaks an `enforced` rule does not ship.

| Partition | File | Covers |
|---|---|---|
| ui | [ui/2026-11-20_layout.md](ui/2026-11-20_layout.md) | text never covered, viewport matrix, clickability |
| ui | [ui/2026-11-20_library-affordance.md](ui/2026-11-20_library-affordance.md) | stations with and without a library |
| ui | [ui/2026-11-20_motion.md](ui/2026-11-20_motion.md) | animation stack and limits |
| navigation | [navigation/2026-11-20_navigation.md](navigation/2026-11-20_navigation.md) | layers, history, deep links, state |
| engine | [engine/2026-11-20_answer-safety.md](engine/2026-11-20_answer-safety.md) | never guess: guards, exits, metrics |
| engine | [engine/2026-12-01_question_frame.md](engine/2026-12-01_question_frame.md) | question frame, topic gate, coverage and span guards |
| data | [data/2026-11-20_data-version.md](data/2026-11-20_data-version.md) | one data version across graph, app and cache |
| process | [process/2026-12-02_handoff.md](process/2026-12-02_handoff.md) | fixed paths, gated commands and checks when work moves between the cloud workspace and the Mac |

`ui/2026-11-19_ui-guardrails-original.md` is the first version (formerly `web/UI_GUARDRAILS.md`), kept for history; `ui/2026-11-20_layout.md` supersedes it.

Automated checks: `fa26/web/globe/ui_layout_check.mjs` (ui, navigation), `fa26/tests/` (engine), `scripts/ablation.py` (engine metrics).
