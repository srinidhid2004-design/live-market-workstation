# Assignment 4 Part 2 — Indicators, Simulated Trading, P&L, and Backtesting

Status: implementation, deterministic verification, and the compliant final silent in-application demonstration are complete. The assessed source is verified on the feature branch; publication of this corrective documentation commit and the authorized merge remain pending at the time of writing. Canvas upload remains manual.

- Public repository: <https://github.com/srinidhid2004-design/live-market-workstation>
- Assessed implementation commit: [`51f74810b4249a23e0723701a6a924c1696dcd36`](https://github.com/srinidhid2004-design/live-market-workstation/commit/51f74810b4249a23e0723701a6a924c1696dcd36)
- Assessed implementation workflow: [Windows deterministic checks #10](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48495159547)
- Silent in-application demonstration video: [finaldemo4.2.mp4](https://drive.google.com/file/d/1sIGHZ32LG2VjqWnPzBfXDxUvLDTaL6MC/view?usp=sharing) (45.8 seconds)

## Completion summary

Part 4.2 adds deterministic AAPL indicators, simulated manual trading and accounting, and sequential historical backtesting to the Part 4.1 Vue/FastAPI workstation. The interface displays two configurable simple moving averages (SMAs), confirmed crossover markers, simulated accounts, orders, fills, cash, positions, realized and unrealized P&L, and saved backtest trades, equity, percentage return, and drawdown.

All trading is simulated. The application has no broker connection, cannot place a real order, gives no financial advice, and makes no profitability claim. Part 4.3 model, agent, Decision API, chat, and automated-trading features are not included.

## Architecture and design decisions

- Python owns candle interpretation, exact indicator calculations, order validation, simulated execution, accounting, and backtest sequencing. Vue renders server results and rejects stale responses; it does not recalculate SMA, crossover, P&L, return, or drawdown.
- Part 4.2 controls and results use bounded HTTP operations. The existing market and replay WebSockets remain unchanged.
- Exact `Decimal`/`Fraction` values are authoritative. Currency rounding is display-only, so a rounded value cannot create a crossover, alter a fill, or change accounting.
- Stable request IDs are resolved before version or pending-order checks. A position version advances only on a fill; the broader account state version also records accepted, rejected, marking, and archival events.
- Manual-account state and disposable backtest state are separate. Reset archives an account and preserves its orders, fills, and P&L history.
- The original Part 4.1 recording remains a protected read-only schema-1 database. Part 4.2 storage is enabled only through an explicit validated schema-2 database; normal startup never migrates the protected recording.
- Backtests use immutable datasets and separate ledgers. A saved run is reproducible from its dataset identity, settings, engine version, decisions, orders, fills, and equity rows.

The detailed contracts are in the [implementation plan](https://github.com/srinidhid2004-design/live-market-workstation/blob/51f74810b4249a23e0723701a6a924c1696dcd36/docs/part-4-2-implementation-plan.md) and [design pipeline](https://github.com/srinidhid2004-design/live-market-workstation/blob/51f74810b4249a23e0723701a6a924c1696dcd36/docs/design-pipeline.md).

## SMA and crossover behavior

For a window of `n`, the confirmed SMA is the exact arithmetic mean of the latest `n` completed candle closes. Missing minutes are not synthesized. Completed candles with partial coverage may contribute, and the coverage remains visible. Warm-up rows report an unavailable value rather than inventing data.

Crossovers compare the full-precision short and long SMA values:

- The first non-equal comparison establishes `above` or `below` but does not emit a signal.
- Equality retains the previous known side.
- A change from below to above emits an upward crossover; above to below emits a downward crossover.
- A forming candle contributes no confirmed SMA, retained-side change, crossover marker, or strategy order. Part 4.2 intentionally has no provisional forming-candle preview.

The constructed closes `13, 10, 7, 13, 19, 7, 1` with SMA windows 2 and 3 produced:

| Candle | SMA 2 | SMA 3 | Retained side | Crossover |
| ---: | ---: | ---: | --- | --- |
| 1 | Unavailable | Unavailable | Unset | None |
| 2 | 11.5 | Unavailable | Unset | None |
| 3 | 8.5 | 10 | Below | None |
| 4 | 10 | 10 | Below | None |
| 5 | 16 | 13 | Above | Upward |
| 6 | 13 | 13 | Above | None |
| 7 | 4 | 9 | Below | Downward |

The independent oracle, one batch calculation, and calculation after every revealed prefix matched exactly. A later revision affected only prefixes in which it had been revealed. An eighth forming candle changed none of the seven confirmed rows. The [constructed SMA image](https://github.com/srinidhid2004-design/live-market-workstation/blob/51f74810b4249a23e0723701a6a924c1696dcd36/docs/evidence/09f-constructed-sma.png) is supporting static evidence; the final video visibly demonstrates candlesticks, SMA 5/20, and crossover markers inside the running Vue application over the saved real Yahoo AAPL snapshot.

## Simulated execution and accounting assumptions

The manual account is AAPL/USD, whole shares, long-only, with no borrowing, margin, short selling, fees, slippage, spread, dividends, taxes, or interest. A new account begins with $1,000. Only one manual order may be pending for an account, and a close stores its accepted quantity. Hold and wait create no order.

An accepted order fills completely at the next eligible observed price after submission. It cannot fill from an already revealed observation, a future observation, a late correction to the past, or stale/unusable evidence. Live or constructed manual evidence is subject to the documented 120-second receipt-relative freshness rule; replay uses its logical receipt-order clock instead of current wall time.

Average cost remains unchanged on a partial sale. Realized P&L is recognized on sells; unrealized P&L uses the latest eligible completed-candle mark. Equity is cash plus market value, and total P&L is realized plus unrealized, which also equals equity minus initial cash.

The known constructed sequence matched the independent accounting reference, SQLite rows, API, and Vue:

| Event | Cash | Shares / average | Realized | Unrealized | Equity | Total P&L |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Buy 4 at 100 | 600 | 4 / 100 | 0 | 0 | 1,000 | 0 |
| Mark at 110 | 600 | 4 / 100 | 0 | 40 | 1,040 | 40 |
| Sell 1 at 110 | 710 | 3 / 100 | 10 | 30 | 1,040 | 40 |
| Mark at 95 | 710 | 3 / 100 | 10 | -15 | 995 | -5 |
| Close 3 at 105 | 1,025 | 0 / Unavailable | 25 | 0 | 1,025 | 25 |

There are exactly three fills and five P&L snapshots; no synthetic initial snapshot is added. Reset archives the $1,025 account and creates a new flat $1,000 account without deleting evidence or fabricating a close. The [simulated P&L image](https://github.com/srinidhid2004-design/live-market-workstation/blob/51f74810b4249a23e0723701a6a924c1696dcd36/docs/evidence/09i-constructed-pnl.png) is supporting static evidence; the final video visibly demonstrates the disposable constructed account, snapshots, orders, and fills through the actual Paper Account Vue interface.

## Backtesting and no-lookahead behavior

Each completed historical candle is processed in this order:

1. Fill an order that was pending from an earlier signal at the current candle's eligible open.
2. Mark the position at the current close and record equity.
3. Advance SMA state using only the completed prefix through the current candle.
4. Submit any newly confirmed signal order for a later candle.

Therefore, a signal cannot fill on the candle that created it. Future candles are not supplied to a past decision, mutating a future candle does not alter earlier decisions, and there is no forced final liquidation. If a final signal has no later candle, the order remains explicitly unfilled with reason `no_next_candle`.

### Constructed eleven-candle reference

With SMA 2/3, $1,000 initial cash, and four-share entries, signals occurred at candles 5, 7, 9, and 11. Three orders filled at the later opens 8, 12, and 18; the last close remained unfilled. The equity sequence was `1000, 1000, 1000, 1000, 1000, 996, 972, 1016, 1016, 1024, 948`.

Final results were cash $944, four open shares at average cost $18, realized P&L $16, unrealized P&L -$68, total P&L and absolute return -$52, final equity $948, return -5.2%, and maximum drawdown `19/256 = 7.421875%`. Batch and stepwise executions matched. The [constructed backtest evidence](https://github.com/srinidhid2004-design/live-market-workstation/blob/51f74810b4249a23e0723701a6a924c1696dcd36/docs/evidence/09j-constructed-backtest.png) includes trades, decisions, equity, drawdown, and the unfilled final order.

### Saved AAPL historical reference

The accepted evidence is one previously authorized, immutable Yahoo Finance AAPL daily snapshot for `2025-01-01` through exclusive `2026-01-01`, unadjusted, normalized from `America/New_York` to UTC. It contains all 250 expected sessions, with no synthetic or forward-filled bars. First and last opens are `2025-01-02T14:30:00Z` and `2025-12-31T14:30:00Z`. Four dividend records are preserved as metadata but are not credited.

The saved SMA 5/20 run used $10,000 and ten-share entries. It contains 250 decisions and equity rows, 17 crossovers (8 upward and 9 downward), actions `buy 8 / close 8 / hold 129 / wait 105`, and 16 filled orders with no rejection or unfilled order. It ends flat at exact cash/equity `9733.0000305175778` (display $9,733.00), realized and total P&L approximately -$267.00, return `-2.669999694824222%`, and maximum drawdown `6.751206%`.

The immutable identities are:

- Snapshot content SHA-256: `51d7a6405af9ba21de6577ee095680712e07277e5353a1e8004703e92c17fef4`
- Provenance SHA-256: `8ce3218495ab3f9b1ac92c7b5fd1acdb081665a0ee48b3f10dfe2d0c109a6fdc`
- Dataset rows SHA-256: `1299ddfae6c70b8999784ce9e85af8f9769f4df5793ab94dbc3c7d96bd851161`
- Evidence database SHA-256: `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`

The [historical backtest image](https://github.com/srinidhid2004-design/live-market-workstation/blob/51f74810b4249a23e0723701a6a924c1696dcd36/docs/evidence/09k-historical-yahoo-backtest.png) is supporting static evidence. The final video visibly demonstrates the same immutable saved run, source/mode labels, final performance, trades, equity, and drawdown inside the actual historical-backtest Vue interface.

## Verification results

The complete [verification log](docs/verification.md) retains preliminary failures as history and records their smallest corrections. No accepted test was weakened or skipped. The checked Windows workflow runs on pushes to `feature/assignment-4-part-2` and `main`, on pull requests targeting `main`, and by manual dispatch.

| Verification layer | Observed result |
| --- | --- |
| Part 4.2 integrated offline acceptance | 301 backend tests in 141.877 seconds, 101 frontend checks, and 15/15 installed-Chrome tests in 4.3 minutes; `pip check`, syntax, zero-warning ESLint, production build, preservation, and cleanup passed. |
| Final local CI qualification | 336 backend tests in 74.513 seconds, 134 frontend checks in 1,707.0513 ms, 97/97 PowerShell verifier checks, and 15/15 installed-Chrome tests in 224.501 seconds. The separately accepted strict browser phase passed 15/15 in 153.440 seconds. |
| Complete local isolated clean checkout | Exact independent no-hardlink checkout, fresh locked Python/npm installs, production audit, backend, PowerShell, persistence, offline, 167 frontend checks, lint, build, and 15/15 Chrome tests passed in 500.421 seconds; owned cleanup released ports 8000/5173. |
| Hosted source-correction run | [Run #8](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48378968522) tested `df82bf94c317ba6f65c00b6771246978713c8790`; both required Windows jobs and every required step passed. Chrome passed 15/15 in both jobs, the production audit exited 0, cleanup proved owned closure and no listeners, and no failure artifact was produced. |
| Hosted prior documentation-head run | [Run #9](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48383266592) tested prior documentation commit `006c51296ae6d5f431f048319e381ef4f8f14afc`; both jobs completed successfully. Application verification logged 167/167 frontend checks, 15/15 Chrome tests, audit exit 0, and complete cleanup in a 259.209-second log span. Isolated committed-files-only verification again passed fresh locks, backend, 167 frontend checks, PowerShell, 15/15 Chrome tests, build, audit, and cleanup in a 379.521-second log span. Failure-summary steps were correctly skipped and the run has zero artifacts. |
| Hosted saved-candlestick source run | [Run #10](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48495159547) tested assessed source `51f74810b4249a23e0723701a6a924c1696dcd36`; both jobs and every required stage passed, failure-summary steps were skipped, and the run has zero artifacts. The application job logged 168/168 frontend checks and 15/15 Chrome tests in a 327.835-second log span; the isolated committed-files-only job passed exact no-hardlink checkout, fresh locks, backend, PowerShell, frontend, lint/build and 15/15 Chrome tests in a 407.664-second log span. Chrome steps took 116.460/126.652 seconds. Both production audits exited 0, and both cleanups confirmed owned closure, removed runtime files, TCP refusal and zero listeners on ports 8000/5173. |
| Initial report/video preflight | On December 9, 2026, installed Chrome displayed the tracked static SMA/P&L evidence and the ignored read-only saved-historical application. The saved view loaded all 250 equity points and matched final equity $9,733.00, return -2.669999694824222%, maximum drawdown 6.751206%, and 16 orders/fills. A separate local-only browser probe found zero console errors, page errors, or external requests; the harness reported zero external-network, write-HTTP, and write-SQLite attempts, no provider, and a read-only database. That preflight remains valid supporting evidence, but the instructor feedback requires the final video itself to use the running Vue interfaces rather than those static images. |
| Final silent in-application demonstration | On December 10, 2026, the guarded ignored launcher prepared four actual Vue tabs: 250 saved Yahoo AAPL candles and decisions with SMA 5/20 and all 17 crossover markers; the disposable constructed Paper Account with five P&L rows, three orders and three fills; the saved historical result and 250-point equity/drawdown chart; and a separately positioned 16-trade history. Manual visual inspection confirmed all required labels and values were legible. Browser/page errors, external requests, Python external attempts, application-provider requests, broker connections, AI-provider connections, write HTTP attempts, and historical-database writes were all zero. Cleanup removed the uniquely owned root and processes, released ports 8000/5173, and preserved both protected database hashes. The initially supplied 136.3-second export was rejected before merge. An unauthenticated cookie-free request to the compliant replacement [finaldemo4.2.mp4](https://drive.google.com/file/d/1sIGHZ32LG2VjqWnPzBfXDxUvLDTaL6MC/view?usp=sharing) returned HTTP 200 for both the share page and public content; the latter reported content type `video/mp4`, filename `finaldemo4.2.mp4`, and 52,533,026 bytes. The downloaded length matched, SHA-256 was `45df8513f34e69621ec5caac3d6f565f9935756ae2ebe6b3b9483a6cc7687381`, installed Chrome measured exactly 45.8 seconds, and the owned verification copy was removed. |

The original protected recording remains schema 1 with 226 observations, integrity `ok`, zero foreign-key errors, no sidecars, and SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Hosted CI uses constructed and injected fixtures; neither protected evidence database is a CI input.

## What the evidence establishes

The evidence establishes deterministic indicator and accounting arithmetic, batch/prefix consistency, completed-candle enforcement, next-open/no-lookahead sequencing, durable simulated histories, exact constructed examples, stable saved-historical results, offline routine tests, locked clean installation, browser presentation, and owned cleanup on local and GitHub-hosted Windows environments.

Constructed fixtures establish known arithmetic and state transitions; they are not vendor market observations. The saved historical snapshot establishes a reproducible sequential backtest over those immutable rows; it is not a live feed. Live evidence belongs to the earlier Part 4.1 observation workflow and is not presented as a Part 4.2 trading result. Every account, order, fill, position, P&L value, and backtest in Part 4.2 is simulated rather than broker-executed.

It does not establish that the static vendor snapshot reproduces exactly what was knowable on each historical date. Later vendor corrections may be present. The one AAPL/year/daily/unadjusted run excludes dividend credits, split-adjusted holdings, fees, slippage, spread, latency, liquidity constraints, taxes, and market impact. It is not a total-return study, live result, broker result, investment recommendation, or evidence of future profitability. CI proves the deterministic software and fixtures; it does not prove current Yahoo availability, market-data accuracy or freshness, or adversarial network isolation.

## Evidence index

- [README and runbook](README.md)
- [Part 4.2 implementation plan](docs/part-4-2-implementation-plan.md)
- [Design pipeline](docs/design-pipeline.md)
- [Complete verification log](docs/verification.md)
- [SMA implementation prompt](prompts/09f-part-4-2-sma-implementation.md)
- [Simulated execution prompt](prompts/09h-part-4-2-simulated-execution.md)
- [P&L/reset prompt](prompts/09i-part-4-2-pnl-history.md)
- [Backtesting prompt](prompts/09j-part-4-2-backtesting.md)
- [Historical evidence prompt](prompts/09kb-finalize-historical-evidence.md)
- [Deterministic Windows CI prompt](prompts/09l-part-4-2-ci-clean-checkout.md)
- [AI-use disclosure](AI-USE.md)

This root-level report is Canvas-ready after the authorized publication and merge checks complete. Canvas upload remains a manual student action and is not performed by the project or its tooling.
