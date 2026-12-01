# Assignment 4, Part 1

Live Market Workstation observes AAPL market data, persists observations in SQLite, calculates candles in Python, and displays them in a Vue dashboard using TradingView Lightweight Charts. Part 4.1 includes synthetic practice history, live updates, status and timestamp inspection, and read-only replay with pause, resume, reset, and bounded playback speeds.

The final report and cleanup fix were published in feature commit `431b78fe5b1ecd9a84e330083a64300651dd3164` and merged into `main` with non-fast-forward merge `d37796bfe726a3ccf1ca8147ba7d2a7ab141305b`. Local and remote branches matched, with a clean worktree and index. The earlier market-data implementation and captured evidence remain traceable at `869d8280f94a883641a80ee6a3bd33d9078c05a4`. [Public repository](https://github.com/srinidhid2004-design/live-market-workstation) · [Final report and cleanup commit](https://github.com/srinidhid2004-design/live-market-workstation/commit/431b78fe5b1ecd9a84e330083a64300651dd3164) · [Published merge](https://github.com/srinidhid2004-design/live-market-workstation/commit/d37796bfe726a3ccf1ca8147ba7d2a7ab141305b)

The demonstration opened and played in an Incognito window while signed out, without requesting access. [Demonstration video](https://drive.google.com/file/d/13_LMt0vXQnsi-PR0Q9yxa5lHuO0lx11B/view?usp=sharing)

## Data path and dashboard

The Python receiver uses yfinance's Yahoo Finance WebSocket for one AAPL subscription. It captures receipt time, normalizes fields, and commits accepted observations to SQLite before calculating or publishing candles. FastAPI serves HTTP history and WebSocket updates through Vite's proxy. Vue renders those results as candlesticks and an aligned volume histogram.

Prices are placed by UTC source time. One-minute candles contain timestamp, open, high, low, close, and volume. Larger `5m`, `15m`, `1h`, and `1d` candles reuse the minute calculation and exchange-aligned sessions, including early closes and daylight-saving changes. Coverage and completion are separate. A candle can finish with partial coverage, and later arrivals can revise it.

The inspector displays the symbol, interval, source, data mode, source age, upstream feed state, browser WebSocket state, source timestamp, receipt timestamp, immutable observation ID, candle completion, and coverage. A connected browser can display an unavailable upstream feed. Unknown volume displays `Unavailable`, known zero displays `0 shares`, and verified known volume displays its value. Cumulative volume requires a reliable pre-minute baseline, a verified field mapping, and nondecreasing totals. Yahoo's stored `day_volume` is preserved, while its candle-volume mapping remains unset.

## Persistence and replay

SQLite retains every unique observation version and the original source and receipt times. A canonical-content fingerprint suppresses exact repeats without adding a row or changing the original receipt time. A verified event identity links a correction to its predecessor within the same source and symbol. Earlier versions remain available for audit. Ambiguous same-time observations remain independent when no verified revision link connects them. Out-of-order arrivals retain their receipt position and update the candle belonging to their source time.

Replay opens SQLite read-only with `query_only` and the live provider off. A source, symbol, and half-open UTC receipt range select observations. The backend advances immutable IDs and recalculates the shared candles from the state available at each position. A correction becomes visible when its ID arrives. Pause preserves the remaining delay, resume continues, and reset repeats the selection. Speeds `1×`, `2×`, and `4×` preserve order. Empty selections produce a clear message. The one-minute replay chart displays `Replay` and `Recorded session — live feed off`.

## Live capture and offline replay evidence

On November 13, one normal-PowerShell live backend using `app.main:create_live_app` opened one Yahoo/AAPL subscription with no retry, alternate symbol or provider, or second live session. It recorded 226 unique observations. Schema version was 1, SQLite integrity was `ok`, and maximum observation ID was 226.

| Public trace | Live capture and offline replay |
| --- | --- |
| Source, symbol, identity | `yahoo_finance`, `AAPL`, observation `193`, no revision |
| Source time (UTC) | `2026-11-13T16:37:16.000000Z` |
| Receipt time (UTC) | `2026-11-13T16:37:20.474437Z` |
| Price and candle close | `358.1301` |
| Live candle OHLC | `358.11 / 358.18 / 358.11 / 358.1301` |
| Stored volume evidence | `day_volume` `13370409` |
| Displayed candle volume and coverage | `Unavailable`, full 1/1-minute coverage, forming candle |

The live screenshot shows Yahoo Finance, Live mode, Live feed, connected browser WebSocket, and source age four seconds. After the live backend stopped, `app.main:app` replayed receipt range `[2026-11-13T16:37:20.474437Z, 2026-11-13T16:37:20.474438Z)` at `4×`. Playback completed with matching identity, timestamps, close, and unavailable volume. The candle remained forming at the selection cutoff. Replay used only the local replay socket and made zero Yahoo requests or subscriptions. [Live screenshot](https://github.com/srinidhid2004-design/live-market-workstation/blob/869d8280f94a883641a80ee6a3bd33d9078c05a4/docs/evidence/08a-live-aapl-receipt.png) · [Offline replay screenshot](https://github.com/srinidhid2004-design/live-market-workstation/blob/869d8280f94a883641a80ee6a3bd33d9078c05a4/docs/evidence/08a-offline-yahoo-replay.png)

Before and after replay, all 226 rows were preserved and the database SHA-256 was identical, `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The November 17 read-only review confirmed this hash, schema, integrity, foreign-key consistency, observation 193, and its candle values. The runtime database stays ignored and outside the public repository.

## Verification and limitations

| Evidence | Result |
| --- | --- |
| December 1 backend checks | All 79 tests passed in 32.053 seconds with the documented polling runner. `pip check` passed and all 40 Python pins matched. |
| December 1 frontend checks | All 13 focused cleanup tests and syntax checks for all 11 JavaScript files passed. ESLint passed with zero warnings. The production build passed with 23 modules. |
| Final normal-PowerShell browser verification | Five tests passed in 39.3 seconds. Health, intentional outage, recovery, recorded-input updates, stale-response protection, and two-run offline replay all passed. Chrome reported no unexpected application errors. The final listener query returned no rows for ports 8000 or 5173. |
| Health and outage values | Direct and proxied health returned HTTP 200 with `{"status":"healthy"}`. The intentional outage produced expected HTTP 500 and `ECONNREFUSED`. Recovery restored the healthy browser state. |
| Constructed replay comparison | Both runs emitted IDs `2, 3, 4, 5, 6` and matched independently calculated close 105 and volume 0. Six rows and SHA-256 `824796bdb1735671dc73e27214e514829bc5500ab68627db2a250dc79778382a` were preserved. The suite retained zero/unknown volume, pause/resume/reset, late-arrival, revision, empty-selection, retired-socket, and zero external/Yahoo-call assertions. |
| Constructed unavailable-feed check | Browser WebSocket stayed connected while upstream became unavailable, then recovered to recorded input. This was separately labeled constructed data. |
| Actual Yahoo capture and replay | The trace and two screenshots above document the live session and its subsequent offline replay. |
| Final safety and integrity checks | Instructor materials, both evidence images, and the runtime database hash were preserved. Read-only database integrity and foreign-key checks passed. Credential, private-path, ignored/generated-file, and whitespace checks passed. |
| Production dependency audit | The student's normal-PowerShell audit reported `found 0 vulnerabilities` after the restricted shell's DNS failure. |
| Public access confirmation | The public GitHub report opened successfully. The Google Drive demonstration opened and played while signed out in Incognito, without requesting access. |

Two preliminary finalization runs each passed 2/5 and failed only during owned-process cleanup. A longer close wait alone was insufficient. The successful correction retains Windows tree termination, then uses the exact spawned child handle on tree-command failure, requires the actual close event within five seconds, and verifies port closure. The subsequent complete suite passed 5/5. The local polling runner emitted non-failing asyncio diagnostics, and focused Node tests emitted the experimental VM-modules warning. The npm version-update notice was informational and caused no dependency or machine-level update.

Yahoo Finance's unofficial feed is availability-sensitive. The short recording covers AAPL only and does not establish long-duration or multi-symbol reliability. Unknown incremental volume remains unavailable when the baseline or semantics cannot be verified. The three instructor CSV rows are synthetic practice data. Constructed revision and outage scenarios establish those behaviors independently of the live session. Parts 4.2 and 4.3 remain future coursework.

Publication, merge, and public report/video access are verified. Upload the root-level `report.md` file to Canvas manually after the documentation status correction is published. [Published report](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/report.md)

Project instructions and evidence are available in the [README](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/README.md), [design notes](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/docs/design-pipeline.md), [verification record](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/docs/verification.md), and [AI-use disclosure](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/AI-USE.md). Relevant instructor records cover [persistence](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/prompts/06-record-observations-in-sqlite.md), [candles](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/prompts/07-form-market-candles.md), [timeframes](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/prompts/07a-derive-higher-timeframes.md), [live display](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/prompts/08-display-live-updates.md), and [replay](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/prompts/09-replay-recorded-observations.md). The student-added [live evidence checkpoint](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/prompts/08a-part-4-1-live-evidence.md) records the integrated trace.
