# Live Market Workstation

Live Market Workstation is a local educational market-data dashboard for a student or reviewer. Its first milestone is to observe live Yahoo Finance updates for AAPL, inspect candlesticks and volume with source and freshness information, and replay previously recorded observations from SQLite.

Assignment 4 is cumulative. Part 4.1 establishes market-data observation, visualization, persistence, and replay. Parts 4.2 and 4.3 build on that foundation at their assigned checkpoints. This educational project prohibits real order execution, financial advice, and profitability claims.

Prompt 01 established the project structure. Student-added Prompt 01a covers governance, AI disclosure, and the local Git baseline. [Instructor Prompt 2](prompts/02-connect-vue-and-fastapi.md) is verified. The Vue connection check reaches FastAPI through Vite, shows an unavailable state when the backend stops, and recovers when it restarts. See [AI-USE.md](AI-USE.md) for the distinction between development assistance and future application AI features.

Assignment 4.1 verified live Yahoo Finance receipt for AAPL and offline replay of the same recorded observation. The complete normal-PowerShell browser suite passed five tests in 39.3 seconds after the owned-child cleanup correction, with no service listeners remaining. The final report and cleanup fix were published in feature commit `431b78fe5b1ecd9a84e330083a64300651dd3164` and merged into `main` at `d37796bfe726a3ccf1ca8147ba7d2a7ab141305b`. The public GitHub report opened successfully, and the demonstration played in signed-out Incognito without requesting access. The [Canvas report](report.md) contains the video link. Canvas upload remains manual. See the [publication record](docs/verification.md#published-commits-and-public-access).

## Assignment 4.1 goals

- Receive actual AAPL updates from Yahoo Finance through the yfinance WebSocket client. Use UTC internally for source timestamps, receipt timestamps, and candle boundaries.
- Record observations in SQLite before deriving candles. Read stored observations back in a stable order so that a reviewer can replay them after a restart.
- Use FastAPI for history and WebSocket updates. Display candlesticks, volume, source, data age, feed status, and candle-completion status in Vue.
- Label live data, synthetic sample data, recorded data, and replay data. Separately indicate delayed or stale data, unavailable feeds, complete and incomplete candles, and known, unknown, or unavailable volume.
- Capture evidence of feed unavailability and recovery when observable. CSV practice uses the instructor's synthetic sample. The graded live-data evidence requires receipt of an actual Yahoo Finance streaming update.

## Assignment 4.2 foundation

Part 4.1 is published through final status commit `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. Part 4.2 begins on `feature/assignment-4-part-2` from that synchronized main-branch baseline. The [implementation plan](docs/part-4-2-implementation-plan.md) defines completed-candle SMA/crossover rules, the common indicator interface, a long-only USD simulated account, weighted-average accounting, sequential historical backtesting, the approved design for copy-only schema-v2 migration, HTTP/UI contracts, and offline verification/CI evidence. Its [foundation prompt](prompts/09e-part-4-2-foundation.md) is a student-added supplement.

The student approved this planning and governance foundation with the [final decisions](docs/part-4-2-implementation-plan.md#approved-final-decisions-and-remaining-checkpoint-boundaries). Manual accounts default to $1,000 USD, permit one pending order, and fix a close quantity at acceptance. Required Part 4.2 interactions use HTTP; existing market/replay WebSockets remain unchanged and new notification sockets are deferred. The original version-1 recording stays read-only and unchanged during development; migration work uses verified copies and any writable v2 runtime has a separate explicit path. The assigned checkpoints below implement indicators, disposable migration checks, simulated execution, P&L history, safe account reset, deterministic sequential SMA backtesting, and the bounded historical adapter. Prompt 09K's original managed-shell attempt failed at DNS; the later separately authorized normal-PowerShell run accepted and independently verified a 250-session Yahoo historical snapshot. Runtime migration remains a later checkpoint. Deterministic CI and clean-checkout verification are implemented in Prompt 09L below; hosted run #8 is the first complete green workflow on the selected-checkout runtime correction. The documentation-triggered workflow for the final feature HEAD remains required. The root `report.md` remains the published Part 4.1 submission record. Part 4.2 actions are explicitly simulated, with no broker connection or real orders.

The Part 4.1 initialization/live-writer commands below document the existing workflow and captured evidence. Do not run them against the protected original recording during Part 4.2 development. Separate v2 runtime selection and migration are future implementation work; this checkpoint changes no application startup behavior.

The original Part 4.2 foundation was committed and pushed as `a8798d10b010963d54171e76d5953304bfd1c54b`. The earlier documentation-only follow-up began from that clean synchronized feature commit and left main at `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. [Activities 3-5 compatibility](docs/part-4-2-implementation-plan.md#part-43-compatibility-informed-by-activities-35) adds planned fill-only position versions, expected-version action validation, immutable evidence, and request-ID outcome retrieval. Part 4.2 remains deterministic; future assessment/tools reuse the same application services and cannot bypass action validation. No model, SDK, key, agent, watchlist, or provider integration is added.

## Confirmed SMA and crossover checkpoint

[Prompt 09F](prompts/09f-part-4-2-sma-implementation.md) implements the first Part 4.2 feature. The existing chart now offers **Short SMA window** (5) and **Long SMA window** (20), **Apply SMA windows**, two named lines, upward/downward crossover markers, and a keyboard-readable **Confirmed SMA evidence** table. Use positive whole-number windows up to 500 with short less than long. The warm-up text gives required and available completed counts; unavailable values remain `Unavailable` and known zero remains zero.

Python calculates exact Decimal/Fraction averages and comparisons from completed closes only. Completed partial-coverage bars count with coverage visible. Equality retains the prior side; the first non-equal comparison establishes a side without a crossover. Forming candles have no confirmed values or markers, and there is no provisional preview. Late rows/revisions affect derived history only at the revealed replay position. These deterministic calculations have no model probabilities or trading behavior.

The read-only `GET /api/indicators/values` uses the same backend history and evaluation context as the chart. Replay requests specify the active selection and revealed position/observation identity. The browser verifies source/mode, interval, windows, evaluation time, replay context, and canonical SHA-256 input/context fingerprints, retiring old requests when those change or the component unmounts. The 09F checkpoint had four HTTP operations and two unchanged WebSocket routes; its schema and original recording were unchanged. Later checkpoint totals appear below. See the [contract](docs/design-pipeline.md#prompt-09f-confirmed-sma-and-crossover) and [verification](docs/verification.md#prompt-09f---deterministic-sma-and-crossover).

From the project root, run frontend unit/cleanup checks with:

```powershell
$frontendChecks = @(Get-ChildItem .\frontend\checks -Filter '*.test.js' -File | Select-Object -ExpandProperty FullName)
node --experimental-vm-modules --test @frontendChecks
```

At the 09F checkpoint, this bounded browser command covered the five earlier regressions and two new SMA flows, using disposable constructed input and no provider connection. The current complete-suite command appears in the 09J section below:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000
```

Both new SMA flows passed in installed Chrome with static built assets, routed WebSockets, and production FastAPI responses carried over an in-process ASGI bridge. They verified every 2/3 value and replay prefix, lines/markers, forming exclusion, validation, and stale-response protection. The [constructed-data screenshot](docs/evidence/09f-constructed-sma.png) shows the two lines, both markers, and all seven numeric rows. This is constructed/routed evidence.

The final 09F normal-PowerShell run passed all **7 tests in 46.0 seconds**, including the corrected request-retirement test and all earlier regressions. The production-only audit reported **0 vulnerabilities**, and neither port 8000 nor 5173 had a listener afterward. The earlier managed-shell loopback restriction and preliminary 6/7 failure remain in the [verification history](docs/verification.md#final-prompt-09f-normal-powershell-acceptance). This constructed evidence does not change the earlier published Part 4.1 evidence. Accounts and P&L were deferred at 09F and are implemented at 09H/09I below; constructed backtesting follows at 09J. Runtime migration, external historical retrieval, CI, and Part 4.3 remain later checkpoints.

## Configurable indicator checkpoint

[Prompt 09G](prompts/09g-part-4-2-configurable-indicators.md) adds one Python registry for single-window SMA and **Rolling price range**, reusing the verified SMA calculator. Each saved instance has its own name, window, immutable version, and enabled state. Rolling range is the highest high minus the lowest low over the last N completed candles. Windows are whole numbers from 1 through 500. Completed partial-coverage candles count with coverage visible; forming candles have no confirmed value, and gaps remain gaps. Python uses exact fractions before display conversion; Vue renders returned values only.

Choose **Configure saved indicators** to load available types. Enter a name/window and save, edit, or enable/disable an instance. The chart adds matching colored lines; each instance exposes its type, window, version, units, warm-up count, and keyboard-readable values. Saved current configurations return after reopening the panel or refreshing. The labeled three-candle constructed fixture yields **Range 2 = 5** and **Range 3 = 6** at its final candle. Invalid zero shows a field error while preserving both saved configurations and their output. See the [constructed screenshot](docs/evidence/09g-constructed-ranges.png).

Saving requires an explicitly selected, validated schema-v2 database through `create_app(configuration_database_path=...)`. Ordinary startup leaves configuration storage disabled and explains its unavailability; it never migrates or writes the protected Part 4.1 recording. Prompt 09G explicitly migrated only generated disposable v1 databases/copies for tests. Its approved 13 STRICT tables were created transactionally; account execution is added separately by Prompt 09H below, without changing that schema. A writable runtime migration still requires separate authorization and a verified archive/copy.

The 09G API added type discovery and configuration list/create/versioned-edit routes, bringing its HTTP total to eight; both market/replay WebSocket contracts are unchanged. Names/settings and chart/source/mode/symbol/interval are validated, retries retain stable request IDs, and stale/conflicting writes fail atomically. Input/context fingerprints and request generations protect saved values across selection, configuration version, and replay changes. Details and bounds are in the [design](docs/design-pipeline.md#prompt-09g-configurable-indicators-and-disposable-schema-v2).

Checks passed **152 backend tests**, **43 frontend checks**, lint, and build. The final normal-PowerShell Playwright suite reported **9 tests passed in 1.0 minute**, including saved Range 2/3 persistence and values 5/6, invalid-zero preservation, delayed-version rejection, and all earlier regressions. Expected outage/teardown ECONNREFUSED/ECONNRESET messages were non-failing; no listeners remained on ports 8000/5173 and no provider or external application request occurred. Earlier routed Chrome checks remain supplemental constructed evidence. Dependencies/locks are unchanged; the prior zero-vulnerability production audit is retained, while the fresh managed audit remains unverified because registry DNS failed. See the [final verification](docs/verification.md#final-prompt-09g-normal-powershell-acceptance).

## Simulated next-observation execution

[Prompt 09H](prompts/09h-part-4-2-simulated-execution.md) adds **Simulated account — no real orders**, with account creation/selection, cash, shares, exact average cost, fill-realized P&L, versions, pending status, and accessible order/fill histories. Choose **Open simulated account** on the chart. Default startup reports unavailable storage; execution requires `create_app(paper_database_path=...)` with an explicit validated schema-v2 database shared with the selected observation context. No database is created or migrated automatically. The repeatable browser test supplies and removes its own constructed disposable database; the protected original recording remains read-only.

A simulated accepted order fills once at the next eligible observed price after submission, with zero fees. Accounts default to $1,000 USD and support AAPL whole shares only, long-only, with no borrowing or shorting. Buy/sell take a positive quantity; close stores the entire positive holding at acceptance. Only one order may be pending. Hold/wait create no order. Already revealed prices, exact repeats, verified revisions, late source times, and unusable live/constructed receipt-relative timestamps cannot fill an order. Replay uses only the server-revealed prefix and its logical clock. Changing replay generation retires execution authority and preserves earlier ledger history.

One Python service owns request-ID idempotency, position-version checks, exact Decimal/Fraction accounting, and atomic fills/snapshots. Position versions advance only on fills; account state versions also record accepted/rejected orders. Lost responses and HTTP 5xx outcomes retain the original request ID/body and require lookup before an explicit identical retry. Historical acknowledgements never replace a newer current account projection. Half-even cents are display-only; Vue performs no financial arithmetic. Seven account HTTP operations brought the 09H total to **15**, with the same two market/replay WebSockets; 09I adds two operations below.

The independent constructed reference is buy 4 at $100 → cash $600, sell 1 at $110 → cash $710 and realized $10, close the stored 3 at $105 → cash **$1,025**, zero shares, average cost `Unavailable`, realized **$25**. This is test evidence, with zero provider connections or profitability claims. See the [execution design](docs/design-pipeline.md#prompt-09h-atomic-simulated-order-execution), [verification](docs/verification.md#prompt-09h---atomic-simulated-order-execution), and [constructed account screenshot](docs/evidence/09h-constructed-account.png). P&L history and reset were deferred at 09H and are implemented at 09I below; constructed backtesting follows at 09J. Runtime migration, CI, and Part 4.3 remain deferred.

The final supplied 09H normal-PowerShell result was **10 Playwright tests passed in 2.0 minutes**, using the bounded `--global-timeout=180000` command below. The first normal-PowerShell complete-suite attempt reached **8 passed and 2 not run** at the earlier 120-second global limit; no test assertion failed and both ports were released. The successful second and final run supersedes that preliminary result. The 09H complete-suite global bound was **180 seconds**; 09J's current command appears below. The **45-second individual default** and **75-second two-run replay limit** remain unchanged. Earlier managed cleanup/readiness failures remain in the verification history. The 09H documentation finalization used the supplied result without another browser run.

The simulated flow matched the independent SQLite reference: buy 4 at 100 → cash 600/shares 4/average 100/realized 0; sell 1 at 110 → 710/3/100/10; close the stored quantity 3 at 105 → 1025/0/Unavailable/25. Exactly four orders remained (three filled, one safely rejected sell), with three fills and three fill snapshots. Position version ended at 3; fill ledger state versions were 2, 4, and 6. Restart preserved the complete ledger, identical retries returned original results without duplicate mutation, historical lookup passed, and hold/wait/rejection preserved balances and positions. Existing health/outage/recovery, recorded-feed, SMA, saved-range, stale-response/socket, and replay regressions passed. Application errors, external browser requests, provider requests, and Python external attempts were zero. No listeners remained on ports 8000/5173; expected outage/teardown ECONNREFUSED/ECONNRESET messages were non-failing.

All 199 backend tests and 63 frontend checks passed during implementation, with zero-warning lint/build and preserved recording evidence. Dependencies remain unchanged. The prior zero-vulnerability production audit is retained; the fresh managed audit failed registry DNS and is not claimed as a pass. See the [verification record](docs/verification.md#prompt-09h---atomic-simulated-order-execution) for the complete evidence and preliminary history.

The historical 09H browser command was:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=180000
```

## Simulated P&L history and safe reset

[Prompt 09I](prompts/09i-part-4-2-pnl-history.md) extends the account panel with **Simulated P&L — no real orders**, a current valuation summary, immutable history, and explicit reset confirmation. Python owns every financial result; Vue renders exact values and server-formatted display strings. Simulated results are educational, are not financial advice, and do not establish future profitability.

Each fill retains its existing immutable snapshot. An open position can receive a separate snapshot when the latest eligible completed candle becomes available in its revealed context. Forming candles create none. A completed-candle event creates no order/fill and increments only account state version. Identical events consume no version or new row. A revealed correction to the latest eligible completed candle can append a new row; an older correction never moves the current mark backward. Earlier rows and fill prices remain unchanged. The valuation interval follows the most recent stored validated order basis and is displayed explicitly; viewing another chart timeframe alone does not change it.

An open account without a usable mark shows `Unavailable` for market value, unrealized P&L, equity, total P&L, and mark provenance, while cash, shares, cost basis, and realized P&L remain known. A flat account has market value/unrealized P&L zero, equity equal to cash, and total P&L equal to realized P&L without needing a quote. Price/time/source and fill or completed-candle context accompany each history row. Display rounding never feeds accounting.

The constructed reference contains exactly five persisted events, with no initial row:

| Simulated event | Cash | Shares | Average cost | Market value | Realized | Unrealized | Equity | Total P&L |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| Buy 4 at 100 | 600 | 4 | 100 | 400 | 0 | 0 | 1000 | 0 |
| Completed-candle mark 110 | 600 | 4 | 100 | 440 | 0 | 40 | 1040 | 40 |
| Sell 1 at 110 | 710 | 3 | 100 | 330 | 10 | 30 | 1040 | 40 |
| Completed-candle mark 95 | 710 | 3 | 100 | 285 | 10 | -15 | 995 | -5 |
| Close stored 3 at 105 | 1025 | 0 | Unavailable | 0 | 25 | 0 | 1025 | 25 |

Reset requires a confirmed action, stable request ID, new name/cash, and the reviewed account state version. It archives the old account, cancels a pending order with `account_reset`, and creates a new active flat account/context with a durable predecessor link. It deletes nothing and creates no close fill or P&L snapshot. Earlier ledgers remain selectable. Identical retries return the same successor account; stale or conflicting requests fail safely. Lost responses require lookup of the original request ID before an explicit identical retry. Delayed account, history, and reset responses cannot replace a newer selection.

The API adds bounded `GET /api/paper/accounts/{account_id}/pnl` and `POST /api/paper/accounts/{account_id}/reset`, bringing the public HTTP total to **17**, with both market/replay WebSockets unchanged. Writes use only explicit disposable v2 copies during this checkpoint; default startup and the original v1 recording remain unchanged. **224 backend tests**, **74 frontend checks**, and the complete **11-test Vite/Uvicorn/Chrome suite (1.6 minutes)** passed. The P&L/reset browser case passed in 11.2 seconds. The [public-safe screenshot](docs/evidence/09i-constructed-pnl.png) shows the five rows and preserved archived account. See the [design](docs/design-pipeline.md#prompt-09i-simulated-pl-history-and-safe-reset) and [verification](docs/verification.md#prompt-09i---simulated-pl-history-and-safe-reset) for exact reset/restart, database, preliminary-failure, and cleanup evidence. At 09I, historical retrieval and model/agent work were deferred; the constructed backtest and saved Yahoo historical evidence are documented below. Model/agent work remains deferred.

## Deterministic sequential SMA backtesting

[Prompt 09J](prompts/09j-part-4-2-backtesting.md) adds an explicitly simulated historical workstation backed by immutable, imported constructed datasets. A backtest is separate from manual paper-account ledgers. It processes candles strictly in order, fills an already-pending order at the next eligible candle open, values equity at that candle close, then derives the completed-candle SMA signal and submits any new order. A decision therefore cannot use a future candle or fill retroactively. Forming candles are excluded, the last order remains unfilled when no next candle exists, and the run never forces final liquidation.

The reviewed eleven-candle AAPL fixture uses SMA 2/3, initial cash $1,000, quantity 4, and zero fees/slippage. It produces four orders and three fills at later opens 8, 12, and 18. The final close is `unfilled/no_next_candle`, leaving cash 944, four shares at average cost 18, realized P&L 16, unrealized P&L -68, total return -52, equity 948, percentage return -5.2%, and maximum drawdown 19/256 (7.421875%). The accessible UI shows dataset provenance, settings, decisions, orders, fills, the complete equity curve, and the remaining open position. See the [constructed screenshot](docs/evidence/09j-constructed-backtest.png).

Nine bounded dataset/run/result operations bring the application inventory to **26 public HTTP operations**; the two existing version-1 market/replay WebSockets remain unchanged. Storage is opt-in through an explicit validated disposable v2 database. Default startup does not create, migrate, or write runtime storage, and the protected Part 4.1 recording remains read-only and byte-identical. Dataset import is local and constructed-only in this checkpoint: there was no Yahoo download, provider request, broker connection, or real order.

Verification passed **262 backend tests**, **92 frontend checks**, zero-warning ESLint, the production build, and the complete **13-test Vite/Uvicorn/installed-Chrome suite in 4.6 minutes**. The initial 180-second complete-suite run reached seven passes with no assertion failure before the global bound; the successful bounded rerun used `--global-timeout=300000`. Existing test-specific limits stayed unchanged. At the 09J checkpoint, only the new backtest factory used a 15-second backend readiness allowance because its additional imports exceeded the then-shared ten-second cold-start allowance; its fixture setup remains bounded at 20 seconds. The [verification record](docs/verification.md#prompt-09j---deterministic-sequential-sma-backtesting) distinguishes those preliminary harness corrections from final acceptance. Historical retrieval is addressed by 09K below; CI/GitHub Actions, runtime migration, models/agents, and Part 4.3 remain later checkpoints.

## Bounded historical snapshot checkpoint

[Prompt 09K](prompts/09k-part-4-2-historical-yahoo-backtest.md) adds a narrow, injectable adapter for unadjusted AAPL daily history, requested from `2025-01-01` through exclusive `2026-01-01`. Its original managed-shell attempt failed at DNS with three observable GET attempts, no response, and no retry. A separately authorized normal-PowerShell run later succeeded: one top-level attempt, zero application retries, four observable GETs (three HTTP 200 and one HTTP 404), and 10.958 seconds of provider time. It accepted all 250 expected sessions with no missing sessions. This is a static Yahoo snapshot, separate from the Part 4.1 live-stream capture and replay, the injected 50-session offline fixture, and the constructed 09J dataset. [Prompt 09K-B](prompts/09kb-finalize-historical-evidence.md) verifies only that saved evidence; no further provider attempt is authorized or needed.

The adapter preserves the source timezone, requested dates, actual sessions, retrieval time, installed library version, actions, missing-session policy, and daily volume evidence. It maps daily session labels through the existing XNAS-to-XNYS calendar, including holidays, daylight-saving changes, and early closes. Unknown volume stays unavailable and verified zero stays zero, including evidence captured before yfinance's internal missing-volume conversion. Missing bars remain gaps. Static unadjusted snapshots may contain later vendor corrections; simulated returns exclude dividend credits and split-adjusted holdings, fees, slippage, spread, latency, liquidity limits, taxes, and market impact.

Trusted Python import uses `BacktestStore.import_historical(snapshot)` with a stable snapshot UUID and canonical content/provenance hashes. Identical retries reuse the saved dataset; changed content or provenance under that UUID conflicts without mutation. The public raw-data importer remains constructed-only and cannot trigger a Yahoo request. Storage still requires an explicit separate validated v2 database; ordinary startup and the protected original recording are unchanged. There are still **26 HTTP operations and two unchanged WebSockets**.

The existing **Historical backtest — simulated** panel labels the saved Yahoo dataset **Yahoo Finance historical snapshot** and **Static snapshot — not live**. The separate injected fixture additionally says **Injected provider fixture - not an actual Yahoo receipt**. The panel displays provenance, the default SMA 5/20/$10,000/10-share settings, server-owned results, equity/drawdown curves and equivalent accessible tables. Dataset, run, and history responses retire across settings and historical/constructed selection changes. Vue performs no strategy or accounting calculation.

The saved actual Yahoo snapshot covers the 250 sessions from first open `2025-01-02T14:30:00.000000Z` through last open `2025-12-31T14:30:00.000000Z` and final close `2025-12-31T21:00:00.000000Z`. Four dividends are preserved as metadata without dividend credits or split-adjusted holdings. Dataset 1/run 1 completed 250 decisions and equity points, 17 crossovers, and 16 orders/16 fills, ending flat with cash/equity **$9,733.00**, realized/total P&L **-$267.00**, return approximately **-2.67%**, and maximum drawdown **6.751206%**. The independent SQLite reference matched exactly; identical dataset/run retries and a fresh-service restart preserved the database hash. The ignored evidence database is separate from the unchanged protected Part 4.1 recording. The [actual saved-run screenshot](docs/evidence/09k-historical-yahoo-backtest.png) was captured in installed Chrome after a focused **24.762-second** pass using the production read-only ASGI application and static built Vue assets over routed local transport. This verifies the saved UI/results; it is distinct from the earlier direct HTTP complete-suite acceptance. Exact fractions, hashes, request counts, provenance, preliminary direct-navigation failures, and focused evidence are in the [09K-B verification](docs/verification.md#prompt-09k-b---successful-saved-yahoo-historical-evidence).

Offline verification separately uses a clearly injected 50-session fixture and an independent standard-library Fraction/SQLite processor. That reference buys ten shares at the later open of 113 and closes at 89, ending flat with cash/equity 9760, realized/total P&L -240, return -2.4%, and maximum drawdown 41/1017. These constructed correctness results differ from the actual saved Yahoo result above. Prior verification passed **301 backend tests**, **101 frontend checks**, zero-warning ESLint, the production build, and **all 15 Playwright tests in 4.3 minutes** under the existing 300-second global bound. No source/test behavior changes in 09K-B require another complete suite run. See the [design](docs/design-pipeline.md#prompt-09k-bounded-historical-snapshot-adapter) and [verification history](docs/verification.md#prompt-09k---bounded-historical-snapshot-and-reproducibility) for ordering, preservation, preliminary harness corrections, and the superseded DNS failure. This static, unadjusted, single-symbol snapshot is not point-in-time historical receipt reconstruction, investment advice, or evidence of future profitability. No further provider attempt is authorized or needed. CI, Part 4.2 report/video, merge, and Canvas work remain deferred.

Run the complete offline browser suite from the project root with ports 8000 and 5173 free:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=300000
```

## Deterministic Windows CI and clean checkouts

Current review status: the normal-PowerShell **Startup -> Browser -> Strict** verification passed completely. Startup passed all three backend launch types under the reviewed **15-second test-harness readiness allowance**. Browser mode passed **all 15 tests in 163.054 seconds**; the subsequent complete Strict mode passed, including **all 15 browser tests in 153.440 seconds**, within the unchanged **300-second** bound. Fresh locked Python/npm installs, dependency/pip and production-audit steps, backend/frontend/PowerShell checks, generated restart persistence, offline enforcement, syntax, zero-warning lint, build and owned cleanup passed. The saved reports contain no browser errors and confirm no listeners on 8000/5173, unchanged source index/runtime and the protected original recording. No numeric vulnerability count is inferred from the audit's retained exit-0 result. Earlier source and managed-shell failures remain historical in the [final three-gate record](docs/verification.md#final-normal-powershell-three-gate-acceptance). This verifies the application base plus the explicitly pinned reviewed helper. The later published 09L commit `6331f3cbf31820ef1a6c34fb4215059e5fc9d5dd` received a failed first hosted run; see the [first hosted-run record](docs/verification.md#first-hosted-actions-run-and-frontend-check-diagnostics).

[Prompt 09L](prompts/09l-part-4-2-ci-clean-checkout.md) adds deterministic engineering checks after the reviewed 09K implementation/evidence was published at `437e1c846ffce505bf63eeb7e21849edc1552fdc`. The workflow was published on the feature branch at `6331f3cbf31820ef1a6c34fb4215059e5fc9d5dd`. [Windows deterministic checks #1](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48088972173) failed at `frontend_checks` without case-level output. The diagnostic commit then produced [run #2](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48098182583), whose bounded records isolated noncanonical temp-root handling in the Playwright-reporter test fixture: 167 checks ran, 150 passed and 17 failed; the retained failures all reported `LMWS_BROWSER_REPORT_REPARSE`. Installation, audit, backend, verifier, smoke and actual cleanup evidence passed in both runs; Chrome and dependent clean checkout were skipped. AutoLoop cycle 1 canonicalized only the owned test fixture's temporary root and was published as `be926855cf268fbaf3316e4cbdaada700a3cfb8f`, without relaxing the production reparse guard, application behavior, functional assertions or deadlines.

[Windows deterministic checks #3](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48100508936) tested that exact cycle-1 commit. Its application job passed completely, including **167/167 frontend checks**, **15/15 installed-Chrome cases** and actual cleanup. Its isolated clean-checkout job alone failed at `backend_tests` after **69.222 seconds**. The one authorized failed-job retry reran only that isolated job and reproduced the same failure after **69.172 seconds**; checkout, fresh locked installation, preservation, dependency, `pip check`, audit, syntax and actual cleanup evidence passed in both attempts. The blind-retry allowance is exhausted. AutoLoop cycle 2 added only bounded, console-only backend failure identities and counts as `31a708c91aa0d4fbaafbcf6dd502df3b9582ec7d`; it did not change the backend command, 600-second bound, locks, offline boundary, assertions or cleanup.

[Windows deterministic checks #4](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48107678538) tested that exact cycle-2 commit. Its application job again passed completely, including 167/167 frontend checks, 15/15 Chrome cases and cleanup. Isolated clean checkout again failed only at `backend_tests`, after **73.700 seconds**. The child diagnostics were accepted without a rejection warning but were captured inside the outer clean-checkout controller and removed with its private raw output, so no test identity reached the hosted console. AutoLoop cycle 3—the final permitted source correction—only double-validates and forwards those already-sanitized lines across that existing controller boundary. Missing or malformed transport remains a warning while the original failure stays authoritative; no raw output, retry, test, lock, deadline, offline or cleanup behavior changes. Hosted CI has not yet passed. See the [run-4 transport evidence](docs/verification.md#fourth-hosted-actions-run-and-final-diagnostic-transport-correction).

[Windows deterministic checks #5](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48112354941) tested diagnostic-transport commit `f036d42b49b0adc59555f49feea4f98fb6fb2218`. The application job passed, including all 15 Chrome cases and cleanup. The isolated checkout reached its backend suite after fresh locked installation, then the bounded child record identified only `test_ci_offline.OfflineBoundaryTests.test_child_environment_reasserts_both_guards_and_preserves_options`. Commit `890d8547c8ab2f3ea2be9a27a81dd1da5ba22181` corrected only that test's nested-checkout provenance assumption while retaining the effective imported guard and existing option checks.

[Windows deterministic checks #6](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48355460827) tested that exact correction. The **290-second** application job passed, including 167/167 frontend checks, **15/15 Chrome cases** and cleanup. The isolated checkout passed fresh locked installation, preservation, dependency, `pip check`, production audit, syntax and all backend tests, then failed only at `powershell_verifier_tests` after **2.334 seconds**. Its final cleanup fields passed even though the cleanup step propagated `previous_check_failed`. The reproduced external-controller topology placed the selected checkout below the controller's disposable root; commit `438703c1f55451f7243ff4595b3fdddd43e5ce5d` instead creates one marked run root with sibling `checkout` and `scratch` directories and exposes only `scratch` as `LMWS_CI_TEMP_ROOT`. Both containment directions, equality, marker ownership, path spaces and cleanup boundaries have focused regressions. The `disposable_parent_refused` guard is unchanged. See the [run-5/run-6 and topology record](docs/verification.md#fifth-and-sixth-hosted-actions-runs-and-sibling-scratch-topology-correction).

[Windows deterministic checks #7](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48365799291) tested `438703c1f55451f7243ff4595b3fdddd43e5ce5d`. Its application job passed every stage, including 167/167 frontend checks, 15/15 Chrome cases and cleanup. The isolated job passed exact checkout, fresh locks, audit, syntax and all backend tests, then failed only at `powershell_verifier_tests`: the verifier test still formed its report-validation Python path beneath the outer controller, although the installed locked venv belongs to the selected inner checkout. The narrow local correction resolves and validates exactly `backend/.venv/Scripts/python.exe` beneath that selected clean checkout, refuses missing/reparse/outside paths and any controller fallback, and retains the controller for its own sanitizer fixtures. The locally reproduced run-7 topology passed 97/97 verifier checks twice; the focused 51-Python/40-Node matrix and a complete fresh clean-checkout run also passed, including 15/15 Chrome cases and cleanup. This is local qualification only; hosted verification of the correction remains pending. See the [run-7 and runtime-lookup record](docs/verification.md#seventh-hosted-actions-run-and-selected-checkout-runtime-correction).

[Windows deterministic checks #8](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48378968522) tested correction commit `df82bf94c317ba6f65c00b6771246978713c8790` and is the first complete hosted pass. The application job's **387.725-second** log span passed audit exit 0, backend/PowerShell/frontend/lint/build, **167/167** frontend checks, **15/15** Chrome cases and cleanup. The dependent isolated job's **460.358-second** log span passed exact no-hardlink checkout, fresh locks, audit, backend and PowerShell verifier stages, frontend/lint/build, **15/15** Chrome cases and cleanup. Both cleanups confirmed owned closure, runtime removal, TCP refusal and zero listeners on 8000/5173; no failure artifact was created. The final documentation-triggered workflow is still required before the feature HEAD is accepted. See the [run-8 hosted evidence](docs/verification.md#eighth-hosted-actions-run-and-first-complete-hosted-pass).

The [Windows workflow](.github/workflows/windows-checks.yml) runs for pushes to `main` and `feature/assignment-4-part-2`, pull requests targeting `main`, and manual dispatch. It uses GitHub-hosted Windows runners, `contents: read`, and concurrency cancellation for superseded runs on the same ref. Its `windows-checks` job has a 20-minute bound; `clean-checkout` depends on that job and has a 30-minute bound. No repository secret is required. Checkout does not persist credentials or fetch tags, and the workflow performs no deployment or repository publication.

| Official action | Reviewed upstream release | Pinned full commit SHA |
| --- | --- | --- |
| `actions/checkout` | [v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1) | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-python` | [v7.1.0](https://github.com/actions/setup-python/releases/tag/v7.1.0) | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |
| `actions/setup-node` | [v7.2.0](https://github.com/actions/setup-node/releases/tag/v7.2.0) | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` |
| `actions/upload-artifact` | [v7.0.2](https://github.com/actions/upload-artifact/releases/tag/v7.0.2) | `cf430e030ddbb5b0abf93d22962f4752f3646cd9` |

The application runtimes are exactly **CPython 3.14.7** and **Node.js 24.20.0**. Python installs only `backend/requirements.lock.txt`; npm uses `frontend/package-lock.json` with `npm ci --ignore-scripts`. The esbuild post-install script remains unapproved. Installed direct and locked versions are checked, and a missing runtime or installed Google Chrome fails clearly. Playwright uses the installed `chrome` channel and downloads no browser bundle. Package installation and the production npm audit use only the official registries; application correctness checks run afterward with the test-only offline boundary enabled.

Run complete local checks from the repository root, using the existing installed environments:

```powershell
& .\scripts\run-checks.ps1 -Stage all
```

The tracked runner also accepts `-Stage preservation`, `backend`, `frontend`, `startup`, `connection_historical`, `browser` or `cleanup`. `-InstallDependencies` explicitly installs the existing locks; `-RequirePrivateDataAbsent` is for CI/clean checkouts and refuses either private recording as an input. Do not apply that absence requirement to a development root that legitimately retains the ignored Part 4.1 capture. `-BasePython` selects an existing exact CPython 3.14.7 executable when discovery is needed. The browser stage retains `--global-timeout=300000` and the existing individual test deadlines. It preserves the health/outage/recovery, recording, replay, indicator, simulated-account/P&L, constructed and injected-historical assertions.

For a verified clean source commit, use the [PowerShell 5.1/7 clean-checkout verifier](scripts/verify-clean-checkout.ps1). The current dirty review tree must be refused; the example is for a clean source checkout, not an instruction to stage/commit or bypass that gate:

```powershell
& .\scripts\verify-clean-checkout.ps1 `
    -SourceRepository (Get-Location).Path `
    -Commit (git rev-parse HEAD) `
    -BasePython (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
```

The source HEAD must equal the requested commit, its worktree/index must be clean, and its history must be complete. The verifier refuses shallow sources. It creates and verifies a full-history Git bundle, checks its exact HEAD identity, and clones only those committed objects into an owned disposable checkout outside the source using `--no-hardlinks --no-checkout`. It checks independent object storage and link counts, rejects shared alternates/common directories and reparse points, checks out the exact commit detached, and runs full Git integrity checks before installing the locks and running application checks. It copies no ignored environment, dependency directory, build output, private configuration, runtime database or provider cache. The CI job explicitly prepares full history in its own approved GitHub workspace with an exact-commit, no-tags fetch; normal verifier invocation never silently changes a shallow source. Synthetic startup/health/history, missing replay storage, generated v2 configuration/account persistence and constructed backtesting remain required. Cleanup closes only owned processes and removes only the verified disposable checkout on success and failure, retaining an earlier failure if cleanup also fails.

Before 09L publication, an external reviewed controller tested a separate clean source clone of the published `437e1c...` base. Those results identify the base commit and external-controller mode; they do not prove that the published 09L tree passed either required GitHub-hosted job. The published 09L commit still requires its own passing clean-checkout and real Actions evidence.

The opt-in application-test guard uses `LMWS_TEST_OFFLINE=1`, Python `scripts/offline/sitecustomize.py`, and the Node `scripts/offline/node.cjs` preload. Owned children inherit the boundary. Python/Node network operations and Playwright HTTP/WebSocket routes allow only localhost and loopback addresses, including `::1` where used; known native curl requests are checked too. A rejected attempt reports `LMWS_EXTERNAL_NETWORK_BLOCKED` without printing a URL, payload or environment. Focused negative tests deliberately request an invalid external destination and verify rejection before network access. This is a controlled test-process boundary, not an adversarial operating-system firewall. It changes no normal production behavior and retrieves no Yahoo data.

Cleanup retains exact process ownership, bounded closure, and port 8000/5173 refusal checks; it never kills a process because it owns a port. Listener inventory is checked when available and otherwise reported as unavailable rather than passed. Failure artifacts have three-day retention and are uploaded only after failure. The sanitizer accepts only approved fixed-schema `verification-summary.json`, `cleanup-summary.json` and the bounded `playwright-summary.json`, copied into `frontend/test-results/ci-sanitized/`; raw logs, screenshots, traces, cookies, headers, environment dumps, private paths, databases, sidecars, provider payloads and caches are excluded. See the [design contract](docs/design-pipeline.md#prompt-09l-deterministic-windows-ci-and-clean-checkout) and [observed verification](docs/verification.md#prompt-09l---deterministic-windows-ci-and-clean-checkout).

The [browser reporter](scripts/playwright-reporter.cjs) checkpoints completed/pending test titles and relative locations, the active test/step, sanitized error category/details, timing, output byte counters/fixed markers and checkout provenance. Its per-run/commit report is limited to 64 KiB and independently validated before the disposable checkout is removed. Raw stdout/stderr is not copied into that report. `-CheckStage browser` on the clean verifier retains fresh locked installation, dependency/pip/audit checks and ownership/offline enforcement while running only the browser phase; its default remains `all`. Every accepted browser result must contain all 15 passing tests, matching provenance and no active test/error. The original 300-second browser, 330-second native and 900-second clean-checkout command bounds remain unchanged.

Preliminary browser-only history, superseded by the final three-gate acceptance: the earlier normal-PowerShell run completed fresh Python/npm locks, dependency and pip checks, and the production audit step, then reported **7 passed, 2 failed, 1 timed out, 1 interrupted and 4 pending**. The two connection cases reached their ten-second backend-readiness limit with `ECONNREFUSED`; the injected-historical case reached its 45-second deadline with a refused local API POST. The unchanged global bound interrupted the P&L case at **300.038 seconds**; the owned browser step exited 1 in **305.881 seconds**. Cleanup and protected-recording preservation passed. Full strict verification correctly did not start after that failure. The measured startup correction and later passing gates are separate observations, preserving the earlier failure rather than relabeling it a pass. See the [backend-startup history](docs/verification.md#normal-powershell-browser-report-and-backend-startup-continuation).

The earlier narrow follow-up recorded per-launch timing/ownership and passed five affected source cases in an owned 95.281-second step; this was not fresh-checkout acceptance. The subsequent normal-PowerShell Startup observation of exact health after **12.482 seconds** justified raising only shared test-backend readiness from ten to fifteen seconds. Fatal health/ownership failures still fail immediately; application behavior, functional assertions, locks and individual/global Playwright deadlines remain unchanged. Pre-publication qualification explicitly pins only the reviewed `frontend/tests/backend-service.js` in the independent base checkout, reports its identity and restores the original helper before the final clean-state check. The completed passing gates identify application base `437e1c...` plus reviewed test harness, not an untouched base-tree run or a hosted-CI pass. Do not rerun those completed suites for this documentation/publication review.

CI establishes repeatable offline implementation and fixture behavior from locked inputs. It does not establish feed availability, live or historical Yahoo receipt, point-in-time data accuracy, profitability, broker execution or investment advice. The protected Part 4.1 recording and ignored 09K historical database are not CI inputs; their existing live/replay/static-snapshot evidence remains separate. No further provider attempt is authorized or needed. Final report/video preparation, merge and Canvas submission remain outside this checkpoint.

An earlier working-tree matrix passed **336 backend tests in 74.513 seconds**, **120 frontend checks**, and **15 Playwright tests in 3.7 minutes** under the original 300-second global bound, plus 30 native PowerShell verifier checks, `pip check`, syntax, zero-warning lint and build. The later current-source non-browser matrix passed **353 backend tests**, **160 frontend checks** and **71 PowerShell verifier checks**, with focus cases counted within their applicable totals. These source results remain distinct from the final normal-PowerShell independent-checkout gates above. All earlier failed or partial browser attempts remain historical evidence; none is silently converted into the final passing run.

Earlier installation history: the original verifier installation exited 1 after 2.017 seconds; its deleted stderr cannot be recovered. A separately observed normal-PowerShell installation of all 40 official PyPI packages and `pip check` established lock/wheel compatibility. Controlled managed-host reproduction identified DNS error 11001 hidden behind pip's no-matching-distribution symptom; the verifier retained its exact bounded installer and zero retries while adding only failure classification. Later managed clone/readiness/source-browser failures are preserved in the [verification record](docs/verification.md#prompt-09l---deterministic-windows-ci-and-clean-checkout). They are now superseded for local acceptance by the successful reviewed three-gate normal-PowerShell run. Both complete browser reports are 15/15 with zero errors, and each mode confirms owned closure, removed temporary/runtime resources, TCP refusal and listener inventory with no listeners. Hosted runs 1-7 remain failed history; run #8 is the first complete hosted pass. Both required jobs must also pass on the documentation commit that becomes the final feature HEAD before final hosted acceptance is claimed.

## Stack and prerequisites

| Layer | Planned technology | Checked on this computer |
| --- | --- | --- |
| Local shell | Windows and PowerShell | Windows x64, build 26300, PowerShell 7.6.9 |
| Backend | Python with type hints | Python 3.14.7 runs directly. The Windows `python` and `py` aliases failed in the project shell. |
| API transport | FastAPI HTTP and WebSocket routes, served by Uvicorn | HTTP routes include `/api/health`, `/api/history`, and `/api/replay/coverage`. Chart updates use `/api/market-feed` or `/api/replay/stream`. |
| Storage | Python standard-library `sqlite3` | SQLite 3.50.4 passed the Prompt 06 recorder and restart checks with constructed observations. |
| Market feed | Yahoo Finance via yfinance | `yfinance==1.8.0` and `websockets==17.4` import in `backend/.venv`. The integrated normal-PowerShell check captured 226 unique AAPL observations in one subscription. |
| Exchange sessions | `exchange-calendars==4.13.2` | AAPL requests `XNAS`, which uses the shared `XNYS` U.S. equity schedule. The alias has no separate Nasdaq-specific exception schedule. |
| Frontend | Vue 3 single-file components with the Composition API, Vite for local development, and TradingView Lightweight Charts | Node.js 24.20.0 and npm 11.19.0 run. The Vue, Vite, and Lightweight Charts 5.3.0 pins are in `frontend/package.json`. |
| Package tools | pip for Python and npm for the frontend | pip 26.2.1 runs in the existing environment. The student completed the npm install from the official registry in normal PowerShell. The 40-pin Python lock was checked against the installed distributions. |

The approved Python environment is `backend/.venv`, created from CPython 3.14.7. The student completed the locked wheel installation through official PyPI in normal PowerShell. All 40 application pins match the installed distributions, and `pip check` passes. HTTPX is used only by the backend `unittest` tests. See [verification](docs/verification.md) for the setup evidence.

## Run locally

For a clean checkout, install the locked frontend dependencies from the project root in normal PowerShell. The current checkout already has these dependencies. The original verified installation generated the lockfile with `npm install`. The `npm ci --ignore-scripts` command below is the locked clean-checkout procedure; current 09L observations and any environmental limitation are recorded separately.

```powershell
$npmCache = Join-Path (Get-Location).Path 'frontend\.cache\npm'
npm.cmd --prefix .\frontend ci --ignore-scripts --registry=https://registry.npmjs.org --cache $npmCache --no-audit --no-fund
```

For a clean checkout on Windows, create the Python environment with the local CPython 3.14.7 executable and install from the exact lock. The current checkout already has this environment.

```powershell
$projectPython = Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.14-64\python.exe'
& $projectPython -m venv --without-scm-ignore-files .\backend\.venv
& .\backend\.venv\Scripts\python.exe -B -m pip --isolated --disable-pip-version-check install --only-binary=:all: --no-cache-dir --index-url https://pypi.org/simple --timeout 5 --retries 0 -r .\backend\requirements.lock.txt
& .\backend\.venv\Scripts\python.exe -m pip check
```

For an existing environment, keep `backend/.venv` and run only the pip commands above in normal PowerShell if installation is needed.

### Start the dashboard

Start the backend and frontend in separate PowerShell windows with the commands in the table below. Open `http://127.0.0.1:5173/`. The default backend serves synthetic CSV history and its matching WebSocket snapshot. A clean checkout can use this mode as soon as dependencies are installed. It starts without a runtime database or Yahoo connection.

The recorded demonstration runs inside the browser SmokeTest. It starts a test-only backend with a disposable SQLite database, injects constructed AAPL observations, and checks the chart through the Vite proxy. It removes the database after stopping the test backend.

### Connection verification

Run the backend test and browser SmokeTest in normal PowerShell with loopback access. The restricted project shell can run imports, syntax checks, lint, and the production build. See [verification](docs/verification.md) for the failed DNS and loopback attempts and the successful normal-PowerShell results.

| Task | Working directory | Command |
| --- | --- | --- |
| Complete backend tests | `backend/` | `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` |
| Backend development server | `backend/` | `.\.venv\Scripts\python.exe -B -m uvicorn app.main:app --host 127.0.0.1 --port 8000` |
| Frontend development server | `frontend/` | `npm.cmd run dev` |
| Stop a manually started service | Its server terminal | Press Ctrl+C |
| Lint | `frontend/` | `npm.cmd run lint` |
| Production build | `frontend/` | `npm.cmd run build` |
| Browser SmokeTest | `frontend/` | `npm.cmd run test:connection -- --global-timeout=300000` |
| Production-only audit | `frontend/` | `npm.cmd audit --omit=dev --registry=https://registry.npmjs.org --fetch-retries=0 --fetch-timeout=5000 --cache .\.cache\npm` |

For the browser SmokeTest, leave ports 8000 and 5173 free. Playwright uses the installed Chrome channel and manages both services. The test checks `http://127.0.0.1:8000/api/health` directly and `http://127.0.0.1:5173/api/health` through Vite. It expects HTTP 200 and `{"status":"healthy"}` before and after restarting the backend, with a visible outage state while the backend is stopped.

After shutdown, check for listeners with `Get-NetTCPConnection -LocalPort 8000,5173 -State Listen -ErrorAction SilentlyContinue`.

The student's official-registry production-only audit reported zero vulnerabilities. The pinned ESLint release has an npm support-window warning, and lint passed with zero warnings. The esbuild CLI reported 0.28.2 and Vite built successfully with the esbuild post-install script still unapproved.

### Synthetic CSV history

`GET /api/history` defaults to three one-minute synthetic practice candles for AAPL from `backend/data/sample-candles.csv`, a byte-for-byte copy of `prompts/data/sample-candles.csv`. The UTC timestamp is the inclusive start of the interval. The 14:30 minute ends just before `14:31:00Z`.

The endpoint supports `interval=1m`, `5m`, `15m`, `1h`, or `1d`, and `symbol=AAPL`. Optional `as_of` accepts a supported ISO 8601 UTC timestamp at or before the current time, with `Z` or `+00:00`. The default cutoff is the request's current UTC time. The CSV contains finished minute summaries, so a row becomes available at its minute's end. Unsupported parameters, duplicate keys, and invalid evaluation times return a bounded HTTP 422. An unreadable or invalid CSV returns a generic HTTP 500.

The response contains `symbol`, `interval`, `as_of`, `candles`, and `metadata`. Each timestamp-ordered candle has exactly `timestamp`, `open`, `high`, `low`, `close`, and `volume`. Each metadata row gives the matching `timestamp`, `coverage` (`full` or `partial`), `observed_minutes`, `expected_minutes`, and `is_complete`. Intraday windows start at the session open, and a daily candle spans one regular session. A window completes at its scheduled end even with partial coverage. Gaps preserve window alignment, and empty windows are omitted. Volume sums observed constituent minutes and is `null` if any contributing volume is unknown.

For example, `/api/history?symbol=AAPL&interval=5m&as_of=2026-11-09T14:35:00Z` returns a 14:30 UTC candle with O/H/L/C/V `100/105/99/104/3550` and partial coverage of three of five minutes. The data remains synthetic. See the [Prompt 07A checks](docs/verification.md#prompt-07a---regular-session-timeframes) and the [PowerShell history check](docs/verification.md#bounded-normal-powershell-check).

### Inspect the chart

The chart defaults to `1m`. Choose `5m`, `15m`, `1h`, or `1d` to load matching HTTP history and open a new WebSocket for that interval. Hover over a candle or use **Inspect candle (UTC)** to see its time, OHLC, volume, coverage, and forming or complete status. In the synthetic `1m` fixture, the close at 14:31 UTC on November 9, 2026 is **101**, with volume of **850 shares**. Unknown volume is displayed as **Unavailable**.

The chart displays source and data mode, source and receipt times, server-calculated age, browser WebSocket state, and upstream feed status. A connected browser can show an unavailable upstream. After a disconnect the browser tries twice, after 1 and 2 seconds. **Reconnect feed** starts a new attempt when the socket is disconnected.

See the [WebSocket contract](docs/design-pipeline.md#prompt-08-market-feed-websocket) and [Prompt 08 results](docs/verification.md#prompt-08---market-feed-websocket).

### Replay recorded observations

Stop the live-mode backend and start the default `app.main:app` backend from the run table. Open the dashboard and choose **Open replay**. Select a recorded symbol and source, then enter the UTC start and end in ISO 8601 format, such as `2026-11-09T14:30:00Z`. The start is inclusive and the end is exclusive. The range selects original backend receipt times and can cover up to 24 hours and 1,000 observations. The replay chart uses one-minute candles. Its timeframe control is disabled while replay is open.

Choose `1×`, `2×`, or `4×` and start the replay. Pause freezes playback. Resume continues from the same observation, and reset clears the chart so the same selection can run again. The backend uses stored observation IDs for arrival order. A late observation or verified revision changes the chart when its turn arrives. The chart shows **Replay**, the original source and receipt times, observation ID, and whether the candle is forming or complete.

Replay reads the saved rollback-journal SQLite database without writing to it. Stop any external writer before replaying. A clean checkout or an empty range displays a no-observations message. The browser SmokeTest creates a separate constructed database and removes it afterward. The offline replay of Yahoo observation 193 matched the original timestamps and close of `358.1301`, with volume `Unavailable` and zero Yahoo requests or subscriptions. The runtime database hash and all 226 rows were unchanged. See the [replay contract](docs/design-pipeline.md#prompt-09-recorded-session-replay), [constructed fixture evidence](docs/verification.md#prompt-09---read-only-sqlite-replay), and [offline Yahoo replay screenshot](docs/evidence/08a-offline-yahoo-replay.png).

### Integrated live check

During the separately authorized AAPL check, the opt-in startup command from `backend/` is:

```powershell
.\.venv\Scripts\python.exe -B -m uvicorn app.main:create_live_app --factory --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 5
```

Run a single backend process for this mode. It opens one AAPL subscription and uses the ignored SQLite database for history and new observations. On November 13, 2026, the integrated check traced observation 193 from SQLite to the live dashboard. The browser WebSocket was connected, the feed was live, and the forming one-minute candle closed at `358.1301` with volume `Unavailable`. The separately constructed feed check showed upstream unavailability and recovery while the browser socket stayed connected. See the [live screenshot](docs/evidence/08a-live-aapl-receipt.png) and [trace record](docs/verification.md#live-yahoo-aapl-capture).

### Initialize the local observation database

From `backend/`, run:

```powershell
.\.venv\Scripts\python.exe -B -m app.observations
```

The command initializes the ignored `backend/data/observations.sqlite3` file with `PRAGMA user_version = 1`. A clean checkout contains no database. After the Python environment is set up, the command creates an empty schema on first use. Running it again preserves the data. An unsupported schema version raises an error. Pass `--db <path>` to use another database in an existing directory. The HTTP backend can still start on a clean checkout and serve health and synthetic history without this initialization.

The `observations` table stores an immutable ID that doubles as receipt order, source and ticker, original integer source time and unit, normalized source and receipt UTC times, price, volume fields, decoded source evidence, a unique content fingerprint, and optional verified event and revision IDs. `ObservationStore.read()` returns all unique versions. `read(current_only=True)` keeps independent observations and the latest stored version in each verified chain. Both support `order="source"` for source-time order. The Yahoo adapter accepts already-decoded messages. Prompt 06 used constructed inputs and disposable databases. See the [identity policy](docs/design-pipeline.md#prompt-06-observation-identity-and-revisions) and [restart evidence](docs/verification.md#prompt-06---sqlite-observation-recorder).

### Form one-minute candles from observations

`app.candles.form_candles()` reads current versions for one source and ticker. It groups observations by UTC source minute, including the minute start and excluding the next boundary. Prices are ordered by source time and then by immutable observation ID, which is the recorder's receipt order. Empty minutes produce no candle. Recalculating after a late observation or a verified correction uses the updated snapshot. Earlier observation versions remain in the recorder for audit.

Each candle has exactly six market-data fields in `data` (`timestamp`, `open`, `high`, `low`, `close`, `volume`) and a separate `is_complete`. The caller supplies a UTC evaluation time. Completion begins at the next minute boundary and does not prevent a later recalculation from changing OHLCV. An optional `as_of` cutoff selects the latest saved revision received by that time and excludes later source times. The same minute calculation feeds the regular-session timeframe aggregator for live and replay data.

For a field explicitly identified as a cumulative session total, volume is the last valid total in the minute minus the most recent valid total strictly before the minute. A missing or invalid in-minute value, missing baseline, or observed decrease yields `None` (JSON `null`). A known zero is `0`. The constructed fixture uses `day_volume` for this calculation. Yahoo's live volume semantics remain unverified. See the [Prompt 07 checks](docs/verification.md#prompt-07---one-minute-candles).

## Project map

| Path | Contents |
| --- | --- |
| `README.md` | Project overview, prerequisites, and run instructions |
| `report.md` | Assignment 4.1 instructor report and demonstration link |
| `AGENTS.md` | Standing project instructions |
| `.gitignore` | Local environment, dependency, build, and runtime exclusions |
| `AI-USE.md` | Course disclosure of development tools and application AI status |
| `backend/` | FastAPI health and synthetic history routes, SQLite recorder, Yahoo message adapter, one-minute candle calculation, backend tests, dependency lock, and ignored local runtime files |
| `frontend/` | Vue connection interface and synthetic candlestick chart, Vite proxy, pinned manifest, and Chrome SmokeTest |
| `docs/design-pipeline.md` | Planned data flow and evidence requirements |
| `docs/part-4-2-implementation-plan.md` | Part 4.2 design decisions, schema/API proposals, acceptance fixtures, and evidence/CI plan |
| `docs/verification.md` | Commands, expected results, and observed results |
| `docs/evidence/` | Public screenshots of live AAPL receipt, offline Yahoo replay, the actual static Yahoo historical snapshot/backtest, and explicitly constructed indicator/account/P&L/backtest checks |
| `prompts/` | 20 original instructor prompts and student-added [governance](prompts/01a-project-governance-and-version-control.md), [live evidence](prompts/08a-part-4-1-live-evidence.md), [submission finalization](prompts/08b-part-4-1-submission-finalization.md), [Part 4.2 foundation](prompts/09e-part-4-2-foundation.md), [SMA implementation](prompts/09f-part-4-2-sma-implementation.md), [configurable indicators](prompts/09g-part-4-2-configurable-indicators.md), [simulated execution](prompts/09h-part-4-2-simulated-execution.md), [P&L history/reset](prompts/09i-part-4-2-pnl-history.md), [deterministic backtesting](prompts/09j-part-4-2-backtesting.md), [bounded historical snapshot](prompts/09k-part-4-2-historical-yahoo-backtest.md), [saved historical evidence finalization](prompts/09kb-finalize-historical-evidence.md), and [deterministic CI/clean checkout](prompts/09l-part-4-2-ci-clean-checkout.md) checkpoints |
| `prompts/data/sample-candles.csv` | Instructor practice sample with three synthetic candles |
| `scripts/` | Tracked deterministic CI, clean-checkout, offline-guard and sanitizer tools |
| `.github/workflows/windows-checks.yml` | SHA-pinned Windows checks; run #8 is the first full green run and the final documentation-triggered run remains pending |
| `handoffs/create-handoff.md` | Handoff instructions |
| `handoffs/current.md` | Latest checkpoint and next task |
