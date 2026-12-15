# Navigation (agreed 2026-11-20, reviewed by an independent pass)

Status: agreed design (2026-11-20), reviewed by an independent pass; not yet implemented in `static/`. The navigation tests in `globe/ui_layout_check.mjs` report `pending` until the page exposes `window.__atlasNav`, then they are enforced.

## Layers

```
Base page (exactly one)                Overlay slot (at most one)        Transient
  Home            /                      Library  /library/<lib>/<item>    Search palette (⌘K / Ctrl+K / button)
  Thread          /t/<thread_id>         Evidence /t/<thread_id>#evidence  never in history
  Libraries index /library               (Library and Evidence replace each other)
```

```
Home  /
 ├─ Hero: globe + ask box ─────────────▶ Thread
 ├─ Hotspots story (pinned, globe)
 ├─ How it works: route map ── station / guard ─▶ Library overlay
 ├─ Libraries index cards ─────────────▶ Library overlay
 └─ Footer: data version, licences

Thread  /t/<thread_id>
 ├─ Top bar: ← Atlas · New thread · History · Libraries ▾ · Search
 ├─ Turn n (anchor #turn-n, never a history entry)
 │    ├─ headline · number · bullets · follow-up chips · "computed on <data version>"
 │    ├─ "31 source rows" ─────────────▶ Evidence overlay
 │    ├─ "Show full dashboard" / "Show route" ── expand in place (state kept)
 │    │        └─ route station / guard ─▶ Library overlay
 │    └─ "how was this computed?" ──────▶ Library overlay at the item used
 └─ Fixed follow-up input

Library overlay  /library/<lib>/<item>
 ├─ Breadcrumb: library path only (plus "from Turn n" when opened from a thread)
 ├─ Item: description · Cypher · parameters · trial run · used by
 ├─ Related links (replace content in place)
 └─ "Ask with this" ─▶ prefill the follow-up input (thread) or the hero ask box (home);
                       if a draft exists, offer Replace / Append
```

## Rules

1. **One base, one overlay, one transient palette.** Opening Library while Evidence is open replaces it. The palette never stacks history.
2. **History.** Only three actions push a history entry: opening an overlay, entering a thread, leaving a thread. Moving inside an overlay (related links, breadcrumb) and moving between turns use `replaceState`. One Back always closes the overlay or leaves the thread.
3. **Every close is one Back.** Esc, the close button, swipe-down on mobile, "Ask with this" and clicking outside all call `history.back()` for an entry the app pushed. For an entry that was loaded cold, they `replaceState` to the base page instead.
4. **Shareable without leaking.** The session lives in an httpOnly cookie. URLs carry only an opaque `thread_id`, which the server checks against the cookie; another browser opening it sees "This thread belongs to another session". A cold load of `/library/...` renders the Libraries index as the base page, and closing the overlay lands there.
5. **State is stored, not guessed.** `history.scrollRestoration = "manual"`; the scroll offset, expanded panels per turn, and the overlay trigger element are kept in `history.state` and `sessionStorage`. On `popstate`: skip any running View Transition, call `ScrollTrigger.refresh()`, then `lenis.scrollTo(y, {immediate: true})`.

## Details that follow from the rules

- **Turns and expiry.** The server keeps the last 12 turns of a thread; a thread unused for 24 hours expires, and one browser session keeps at most 20 threads. A follow-up sent to an expired or unknown thread is answered on its own and the page says so ("Earlier turns in this conversation expired ..."). Questions are rate-limited per session (60 per 10 minutes) and for the whole site (300 per hour, IATI_GLOBAL_HOURLY; decided 2026-12-03 instead of a password, so the demo stays open). The site limit says "The demo has reached its hourly limit of questions". A new question always appends to the end; it never branches from an earlier turn. Each thread is per tab, so New thread in one tab does not touch another. Home shows "Resume thread" only after the server confirms the thread exists.
- **Data versions.** Each turn stores the data version it was computed on and shows it. Library URLs of renamed or removed items redirect or show a removed notice instead of a 404.
- **In-flight answers.** A response that arrives after the user navigated away renders in its turn without touching history or scroll.
- **Accessibility.** The overlay is a modal dialog; the base page is `inert` while it is open. Replacing overlay content moves focus to the new heading and announces it with `aria-live`. Closing returns focus to the trigger. `document.title` names the current layer.
- **Shortcuts.** ⌘K on macOS, Ctrl+K elsewhere (prevented only when focus is inside the app), plus a visible search button for touch.
- **Mobile.** The overlay is a full-screen sheet with a back arrow and a one-line context header ("from Turn 2"). Edge swipe and sheet swipe both resolve to a single `history.back()`. The follow-up input follows `visualViewport` above the keyboard.
- **Home links.** "← Atlas" and the logo call `history.back()` when the previous entry is home; otherwise they push home.
- **Motion.** View Transitions and GSAP are feature-detected; `prefers-reduced-motion` turns off transitions, Lenis and scroll-linked animation.

## Navigation API the tests rely on

The server serves `index.html` for `/library/*` and `/t/*` so cold deep links load the app. The page exposes `window.__atlasNav` with `state()` returning `{base, overlay, threadId, turn}` and `open(path)` for test setup. The layout check uses it to verify: one Back closes the overlay after several in-overlay moves; Esc and Back leave identical history length and state; a cold `/library/...` load has the Libraries index as base and closing does not leave the site; scroll position inside the pinned route section is restored after an overlay round trip; base-page controls under an open overlay are `inert` (and are excluded from the clickable check).

## Rule ids

| Id | Rule | Status | Enforced by |
|---|---|---|---|
| NAV-1 | One base page, at most one overlay (Library or Evidence, replacing each other), one transient search palette. | agreed | N4 |
| NAV-2 | Only opening an overlay, entering a thread and leaving a thread push history; moves inside an overlay and between turns use `replaceState`. One Back closes the overlay. | agreed | N1 |
| NAV-3 | Every close path equals one Back (Esc, close button, swipe, "Ask with this", click outside). | agreed | N2 |
| NAV-4 | Session in an httpOnly cookie, URLs carry only an opaque thread id; a cold `/library/...` load has the Libraries index as base. | agreed | N5 |
| NAV-5 | Scroll offset, expanded panels and overlay trigger are stored and restored on `popstate`. | agreed | N3 |
| NAV-6 | A long pinned walkthrough (the route, 10 steps) shows a small Skip control next to its step counter that jumps straight to the next section; that section shows "Back to the route", which returns to step 01 with the map pinned at the top. Jumps are instant (the site sets `scroll-behavior: smooth`, which would otherwise glide through every step), the arriving block fades in, and focus moves to the counterpart control. Both use the route's pill style. | enforced (mock) | checks P3, P4 |
| NAV-7 | After a single-number or grouped answer (not a list, not an answer that cites no source row) the turn offers "Is this what you were looking for?" with Yes / Not quite. Yes opens the full dashboard for that answer as one history push (the thread banner "from Turn n" returns with one Back); Not quite, typed or clicked, asks what to change and prefills the follow-up; a reply that neither confirms nor refines (new question, thanks) is answered as itself and the offer is dropped. A confirmation never re-runs the model; a cold `/t/<id>/d/...` link opens the dashboard with the thread as base. | enforced | tests/test_confirm_dashboard.py |
