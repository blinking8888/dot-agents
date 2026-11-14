# Agent Learnings

## Agedashi Calendar & Event Manager

### 1. Multi-Pass Optimistic Reconciliation
- When optimistic deletes and edits are applied locally, user navigation (such as changing months) triggers re-renders from in-memory or cached data before background fetch cycles finish.
- If pending mutations are purged prematurely upon finding or not finding an event, the old state resurrects.
- Keep a 60-second grace window for `op === "delete"` and only retire `op === "edit"` when confirmed by the server without `_optimistic: true`.

### 2. Attribute Escaping in HTML
- Interpolating text into input value attributes (`value="' + esc(val) + '"`) requires escaping double quotes (`"`) as `&quot;`, single quotes (`'`) as `&#39;`, and ampersands (`&`) as `&amp;`. Omitting quote escaping truncates user strings at the first quotation mark.

### 3. Kiosk Modal Safety
- In Android WebView / Fully Kiosk, native `window.alert()` and `window.confirm()` can block or behave inconsistently.
- Always use inline error containers (`#em-edit-err-<idx>`, `#em-add-err`) and two-step inline action buttons (Edit -> Save/Cancel, Delete -> Confirm/Cancel).

### 4. Date Stepper DST Boundaries
- In JavaScript date arithmetic, `new Date(year, month - 1, day)` defaults to midnight `00:00:00`.
- Crossing Daylight Saving Time boundaries at midnight can shift the calculated day back by 1 hour into the previous day.
- Specify hour 12 (noon) `new Date(year, month - 1, day, 12)` when calculating date stepping.

### 5. In-Flight Request Guards
- Always disable trigger buttons (`disabled = true`) when dispatching asynchronous requests and re-enable in all completion handlers (`onload`, `onerror`, `ontimeout`, and validation aborts).

### 6. Node.js Mock DOM Test Suites
- Real `setTimeout(..., 180000)` and `setInterval` in loaded client scripts keep Node's event loop active, causing test timeouts.
- Stub `setInterval` to return a dummy timer ID and wrap `setTimeout` to call `t.unref()` so tests terminate cleanly.

### 7. Ticker State Invalidation and Midnight Boundaries
- When polling or ticking every second, checking `html !== lastBannerHtml` before updating `innerHTML` prevents unnecessary DOM mutations and preserves smooth CSS ticker animations on resource-constrained tablets.
- In event duration math, crossing midnight must use strictly less-than (`endMin < startMin`) rather than `<=`, otherwise zero-duration or same-time events (`end_time === time`) unintentionally gain 1440 minutes and fail to auto-expire.

### 8. Single-Page Application Client Cache Invalidation
- When backend data updates in a long-lived dashboard, browser tabs and kiosk displays running an in-memory session continue executing the JavaScript version loaded at page start.
- When new frontend logic (such as banner streaming) is deployed, existing client tabs must be refreshed to execute the new code.
- Always include `Cache-Control: no-cache` meta tags in `<head>` and ensure CSS animation transitions from static to active force DOM reflow (`void el.offsetWidth`) and set explicit animation styles so mobile WebViews start keyframe animations reliably.

## Semantic Code Search & Agent Skills (Scout & Code-Embed)

### 1. Skill Segregation by Intent
- Segregate indexing/management skills from search/exploration skills. Keeping search triggers in an embedding management skill causes context pointer collisions and confusion.
- Keep leading words front-loaded in skill descriptions (`Explore codebases with semantic search...` for Scout vs `Index source code into local SQLite vector embeddings...` for Code-Embed).

### 2. Auto-Embedding in Exploration Skills
- Agents exploring an unfamiliar codebase should not have to manually run an index check before searching.
- Wrapping search with a check for database existence and non-zero chunk count enables auto-indexing transparently. Emitting progress logs to `stderr` keeps `stdout` purely structured JSON for calling agents.

### 3. Portable PEP 723 Script Resolution
- Standalone CLI scripts (`# /// script`) executed across multiple repos or skill directories need deterministic module resolution for sibling skills.
- Checking candidate paths relative to `Path(__file__)` as well as user skill stores (`~/.agents/skills`, `~/.gemini/skills`) ensures seamless imports without requiring global Python environment alterations.

