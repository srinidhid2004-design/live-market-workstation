# Assignment 4.2 implementation plan

## Status and repository baseline

The student approved this foundation plan on December 1, 2026 with the final refinements recorded below. This checkpoint updates planning and continuity records only. Implementation remains reserved for later assigned checkpoints. It implements no indicator, simulated account, accounting, backtest, migration, historical retrieval, or CI workflow. The attached [foundation prompt](../prompts/09e-part-4-2-foundation.md) governs this checkpoint. Instructor requirements remain in [09a](../prompts/09a-calculate-moving-averages.md), [09b](../prompts/09b-create-chart-indicators.md), [09c](../prompts/09c-build-paper-trading.md), and [09d](../prompts/09d-record-profit-and-loss.md).

The original foundation began from `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f` (`Record Assignment 4.1 publication`) and was committed/pushed as `a8798d10b010963d54171e76d5953304bfd1c54b` (`Plan Assignment 4.2 implementation`). This professor-material refinement starts from that clean synchronized commit on `feature/assignment-4-part-2`. Local/remote main remain at `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. Origin is the public [live-market-workstation repository](https://github.com/srinidhid2004-design/live-market-workstation). Preserve the published foundation commit without amendment or rewriting. This session performs no staging, commit, push, merge, or provider request; its reviewed manual block prepares a separate follow-up commit on the feature branch only.

### Existing architecture inventory

| Existing element | Verified baseline and intended reuse |
| --- | --- |
| Python/FastAPI | Python 3.14.7 in `backend/.venv`, 40 installed pins matching `backend/requirements.lock.txt`, and a passing `pip check`. Reuse application factories, bounded validation, public errors, lifecycle ownership, and the coordinator. |
| Candle calculation | `backend/app/candles.py` and `timeframes.py` calculate OHLC and volume from available current observation versions. Reuse them for live, recorded, and replay input. Intervals are `1m`, `5m`, `15m`, `1h`, and `1d`, with exchange-aligned regular sessions. `XNAS` uses the existing shared `XNYS` calendar alias. |
| Observation/replay | `observations.py`, `yahoo_observations.py`, `market_feed.py`, `replay.py`, and `replay_routes.py` retain receipt order, verified revision links, UTC times, and source identity. Replay reveals ID-ordered prefixes through the same candle logic, opens SQLite read-only, and sets `query_only`. |
| Current HTTP | `GET /api/health`, `GET /api/history`, and `GET /api/replay/coverage`. |
| Current WebSockets | `/api/market-feed` and `/api/replay/stream`. Keep separate browser-connection and upstream-feed states. |
| Vue/chart | `App.vue`, `components/CandleHistory.vue`, and `components/ReplayControls.vue`, plus `marketFeed.js` and `replayFeed.js`. Reuse Lightweight Charts, the candle inspector, volume presentation, and request/socket retirement safeguards. |
| Frontend environment | Node 24.20.0, npm 11.19.0, eight direct exact pins in `package.json` and lock v3. All 133 applicable installed Windows package entries match the lock, with 50 other-platform optional entries excluded. Vue is 3.5.44 and Lightweight Charts is 5.3.0. |
| Current SQLite | SQLite 3.50.4, `user_version=1`, one STRICT `observations` table with 13 columns, two explicit indexes, three unique autoindexes, and a composite self-FK for verified revisions. No account or indicator tables exist. |
| Existing checks | Eight backend test modules with 79 cases, five Playwright cases in two specs, and 13 focused process-cleanup cases. Existing commands are below and in the [README](../README.md#connection-verification). These are baseline inventory counts, with previous outcomes preserved in the [verification record](verification.md). |

The ignored runtime recording still has 226 unique rows, maximum ID 226, integrity `ok`, and no foreign-key violations. Read-only before/after inspection retained SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Observation 193 retains source `yahoo_finance`, AAPL, source UTC `2026-11-13T16:37:16.000000Z`, receipt UTC `2026-11-13T16:37:20.474437Z`, price `358.1301`, cumulative day-volume evidence `13370409`, and no revision. This is existing Part 4.1 evidence. It establishes no Part 4.2 feature result.

### Product and calculation boundaries

All accounts, orders, fills, P&L, and backtests must say **Simulated**. No broker connection, real order, financial advice, profitability claim, decision agent, or other Part 4.3 feature is included. Keep live, recorded, replay, constructed, synthetic CSV, and historical/backtest inputs visibly distinct. Browser socket connectivity never implies an upstream provider is connected.

Production indicator and account arithmetic belongs in Python. Vue renders server-owned results and sends explicit user actions. Reuse the existing candle calculation and exchange boundaries. A historical provider's validated OHLC bars are imported candle inputs, not a second observation-to-candle implementation. Each evaluation carries source, mode, symbol, interval, completion, coverage, available-prefix identity, and configuration version. Independent same-timestamp observations remain independent unless the existing verified revision identity links them. Exact duplicate suppression and revision selection remain unchanged.

The common indicator contract accepts ordered completed candles, validated type-specific settings, and an evaluation context. It returns one timestamped value or a warm-up null per candle, units, and the input fingerprint. SMA uses closes. Rolling range uses highs/lows and has price units. Recompute from only the available receipt prefix after a late arrival or correction. Do not reveal a stored future revision. Default SMA windows are 5/20, with positive whole-number validation and short less than long. Compare exact decimal-derived rational values before display rounding.

Manual actions are deliberate user requests. A forming candle cannot generate a confirmed indicator signal or signal-derived order. A manual request can remain pending until the next eligible observation price, independent of whether its containing candle is forming. Omit the provisional forming-candle preview throughout Part 4.2.

## Required SMA reference

Use completed closes `13, 10, 7, 13, 19, 7, 1`, short window 2 and long window 3. The value at a candle includes that completed candle. A missing window is unavailable. Equality preserves the last non-equal side. The first non-equal comparable pair establishes a side without a signal.

| Candle | Completed close | SMA 2 | SMA 3 | Retained side | Confirmed crossover |
| --- | ---: | ---: | ---: | --- | --- |
| 1 | 13 | Unavailable | Unavailable | Unset | None |
| 2 | 10 | 11.5 | Unavailable | Unset | None |
| 3 | 7 | 8.5 | 10 | Below | None |
| 4 | 13 | 10 | 10 | Below | None |
| 5 | 19 | 16 | 13 | Above | Upward |
| 6 | 7 | 13 | 13 | Above | None |
| 7 | 1 | 4 | 9 | Below | Downward |

The fixture has exactly two signals, at candles 5 and 7. A first comparable pair that is equal leaves the side unset until a non-equal pair exists. This case deserves a separate check. Compare before any display rounding. The independent oracle should implement rolling arithmetic separately, using exact decimal-to-fraction values or the already-installed pandas rolling implementation. Production must not call the oracle.

Default production windows are 5 and 20. Validate positive whole numbers with short less than long. Count actual completed candles, including candles whose coverage metadata is partial. Do not synthesize missing candles. Preserve coverage separately so an incomplete observation history remains visible. A forming candle contributes no confirmed SMA value, crossover marker, or strategy order. Part 4.2 has no provisional forming-candle preview.

## Required rolling-range reference

For highs/lows `(12,9), (15,10), (13,11)`, rolling range is `max(highs) - min(lows)` in the same price units as the instrument.

| Candle | High | Low | Range 1 | Range 2 | Range 3 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 12 | 9 | 3 | Unavailable | Unavailable |
| 2 | 15 | 10 | 5 | 6 | Unavailable |
| 3 | 13 | 11 | 2 | 5 | 6 |

The browser acceptance check creates named configurations `Range 2` and `Range 3`, observes 5 and 6 at candle 3, refreshes, and finds both unchanged. Submitting zero must produce a field-specific safe error without replacing valid configurations.

## Required manual account and P&L reference

Start this disposable account at $1,000. The manual fill is the next eligible observed price after request acceptance. The example prices below are new observations deliberately delivered after each corresponding request. The mark events do not create orders.

| Event | Cash | Shares | Average cost | Market value | Cumulative realized | Unrealized | Equity | Total P&L |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial | 1000 | 0 | Unavailable | 0 | 0 | 0 | 1000 | 0 |
| Buy 4 at 100 | 600 | 4 | 100 | 400 | 0 | 0 | 1000 | 0 |
| Value at 110 | 600 | 4 | 100 | 440 | 0 | 40 | 1040 | 40 |
| Sell 1 at 110 | 710 | 3 | 100 | 330 | 10 | 30 | 1040 | 40 |
| Value at 95 | 710 | 3 | 100 | 285 | 10 | -15 | 995 | -5 |
| Close 3 at 105 | 1025 | 0 | Unavailable | 0 | 25 | 0 | 1025 | 25 |

Exactly three fills persist. A retry with the same stable request ID and same payload returns the original order result. A reused ID with a conflicting payload is rejected. Selling after the last row is rejected. Hold and wait produce no order or fill. A separate average-cost check can buy 2 at 100 and 2 at 120, establishing average 110, then sell 1 at 130 to realize 20 while the remaining three retain average 110.

For an open position without a usable valuation, market value, unrealized P&L, equity, and total P&L are unavailable. Cash, quantity, cost basis, and cumulative realized P&L remain known. For a flat account the market value and unrealized P&L are zero without requiring a price.

## Sequential backtest reference

The default strategy is long-only SMA 5/20 with $10,000 and 10 shares per entry. An upward crossover attempts one entry only when flat. A downward crossover closes an existing long position. Repeated same-side signals, an up signal while already long, or a down signal while flat create no extra order. Record a hold/wait/skip decision and its reason. Warm-up produces no order. Validate cash/holdings at submission and again at the next eligible completed candle's open. Keep zero fees and slippage explicit. A missing next bar leaves an unfilled order; never force a final exit. A positive return is not required. Historical simulated returns provide no evidence of future performance.

This separate constructed reference intentionally uses SMA 2/3, $1,000, and four shares to keep every expected result hand-verifiable. The dashboard demonstration defaults remain SMA 5/20, $10,000, and ten shares per entry.

Each row is a one-minute regular-session candle beginning on November 9, 2026 at 14:30 UTC plus its zero-based row index. The high and low pairs make every OHLC row valid. Give the constructed dataset an explicit source label and a fixed snapshot fingerprint. The fixture does not require a historical download.

| Candle | Open | High | Low | Close | SMA 2 | SMA 3 | Crossover |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 12 | 14 | 11 | 13 | Unavailable | Unavailable | None |
| 2 | 12 | 13 | 9 | 10 | 11.5 | Unavailable | None |
| 3 | 9 | 10 | 6 | 7 | 8.5 | 10 | None |
| 4 | 8 | 14 | 7 | 13 | 10 | 10 | None |
| 5 | 14 | 20 | 13 | 19 | 16 | 13 | Upward |
| 6 | 8 | 9 | 6 | 7 | 13 | 13 | None |
| 7 | 6 | 7 | 0.5 | 1 | 4 | 9 | Downward |
| 8 | 12 | 14 | 11 | 13 | 7 | 7 | None |
| 9 | 14 | 20 | 13 | 19 | 16 | 11 | Upward |
| 10 | 18 | 21 | 17 | 20 | 19.5 | 52/3 | None |
| 11 | 18 | 19 | 0.5 | 1 | 10.5 | 40/3 | Downward |

The signal on candle 5 submits a buy and cannot fill at its close of 19. It fills four shares at candle 6's open of 8. The signal on candle 7 closes them at candle 8's open of 12, realizing 16. The signal on candle 9 buys four at candle 10's open of 18. The downward signal on final candle 11 submits a close with no eligible later bar, so it remains unfilled.

| After candle | Fill during this bar | Cash | Shares | Average cost | Realized | Unrealized at close | Equity |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1–5 | None | 1000 | 0 | Unavailable | 0 | 0 | 1000 |
| 6 | Buy 4 at 8 | 968 | 4 | 8 | 0 | -4 | 996 |
| 7 | None | 968 | 4 | 8 | 0 | -28 | 972 |
| 8 | Close 4 at 12 | 1016 | 0 | Unavailable | 16 | 0 | 1016 |
| 9 | None | 1016 | 0 | Unavailable | 16 | 0 | 1016 |
| 10 | Buy 4 at 18 | 944 | 4 | 18 | 16 | 8 | 1024 |
| 11 | None, final close pending | 944 | 4 | 18 | 16 | -68 | 948 |

Expected final cash is 944, quantity 4, average cost 18, realized 16, unrealized -68, equity 948, and total P&L -52. Absolute return is -52 and percentage return is -5.2%. The close equity sequence is `1000,1000,1000,1000,1000,996,972,1016,1016,1024,948`. Maximum drawdown is `(1024-948)/1024 = 19/256 = 7.421875%`, measured over these close-equity points including initial equity. There are four accepted orders, three filled orders, three fills, and one unfilled final close. The order was pending at submission and is reported `unfilled/no_next_candle` at completion. The open position stays open.

## Approved event and revision boundaries

1. A historical backtest uses an immutable candle snapshot, its content fingerprint, symbol, interval, source, requested/actual ranges, adjustment choice, timezone normalization, import/retrieval time, and missing-bar policy. The batch driver iterates the same event processor as stepwise replay.
2. At a new completed historical bar, execute a prior pending order from that bar's open first. Then mark the position at the bar close, advance confirmed indicators using that close, and create a new eligible decision. No current-bar high, low, or close is supplied to the fill calculation before that fill.
3. Signal evidence keeps the signal candle start and completion time. Fill evidence keeps the next candle start/open time and the later completed-bar availability event used by the historical engine. This prevents an effective open execution time from being confused with when the full OHLC row became available to the engine.
4. Manual/replay orders keep the accepted request time and observation-ID watermark. The next matching-source/symbol observation after that watermark is tested against the execution-usability rules below. ID is the authoritative receipt-order tie-breaker when clocks are equal or move backward. Its original source and receipt times remain attached to every event. Execution usability, including the late-event exclusion below, is separate from retention and candle placement. Unknown volume does not supply a liquidity estimate.
5. Exact repeat observations cannot create a second fill. Rechecks of cash and shares, fill insertion, position cost, cash update, and the corresponding P&L event commit atomically. A crash before commit changes none of them. A retry after commit returns the existing result.
6. A late observation or verified revision can change displayed candles and derived indicator history only when that observation arrives. Keep the earlier calculation and decision evidence. A changed historical marker cannot place, move, cancel, or duplicate a prior simulated fill. Confirm a trade-eligible signal only for a newly processed completed-candle decision event. This correction boundary is approved.
7. Decision identity includes the account/run, configuration version, symbol, interval, candle timestamp, and decision kind. The event evidence also stores the input snapshot/prefix or observation watermark and indicator/candle fingerprint. Resetting a disposable backtest creates a new run with reproducible results. It never resets the manual account or removes Part 4.1 observations.
8. Completed candles with partial coverage remain eligible under the stated instructor rule. Their coverage is carried in indicator and decision evidence. Gaps remain gaps, and no synthetic bar is inserted to fill a window.

## Approved implementation order

1. Preserve this approved plan and its final refinements. Publish the planning records only through the reviewed manual feature-branch block. Obtain the next assigned implementation checkpoint before changing behavior.
2. Implement and verify pure Python confirmed SMA/crossover arithmetic against all fixture rows, an independent exact oracle, and batch versus prefix input. Add display lines and accessible numeric equivalents.
3. Introduce the common indicator interface, then rolling range, per-instance configuration, safe validation, and transactional persistence/migration.
4. Implement one reusable manual execution function with order idempotency and atomic account/fill transitions, then browser controls and restart evidence.
5. Add weighted-average P&L and idempotent valuation snapshots, then validate the exact $1,000 table and account history in SQLite and Vue.
6. Drive the shared indicator and accounting components from the sequential historical backtest engine. Validate the 11-bar reference, prefix-invariance checks, pending final order, open final position, and batch/stepwise equality.
7. Add the bounded, snapshotted Yahoo historical demonstration only at its approved checkpoint. Keep routine automated tests offline, using deterministic constructed data.
8. Add deterministic CI, README clean-checkout verification, full regression/browser/audit/integrity checks, and final evidence review before any commit authorization.

## Verification matrix additions

| Category | Input and action | Exact acceptance |
| --- | --- | --- |
| Hand-calculated | Seven closes, windows 2/3 | Every SMA/warm-up cell and exactly the two signals above |
| Independent-reference | Separate Fraction oracle or pandas rolling | All values match before display rounding; no production import of oracle |
| Constructed incremental | Reveal each completed candle | Every prefix matches batch output; forming close emits no confirmed signal |
| Constructed equality | First comparable pair tied, then non-equal | No initial signal; tied rows retain the known side or remain unset |
| Constructed revision | Change a past close after its decision | Chart/indicator history updates only at arrival; prior execution evidence and fills persist unchanged; no retroactive order |
| Automated browser | SMA/range configuration and invalid zero | Numeric accessible values and markers match; valid configurations survive refresh |
| Constructed manual | $1,000 instructor sequence | Exact five P&L rows, three fills, average cost preserved after partial sale |
| Constructed persistence | Retry request, restart backend, replay same event | One order/fill/snapshot per stable idempotency key; no duplicate account mutation |
| Constructed rejection | Invalid quantity, insufficient cash, oversell, conflicting retry | Safe bounded error, zero unintended cash/position/fill changes |
| Constructed backtest | Eleven-bar fixture above | Four orders, three fills, one unfilled final close, final equity 948 and MDD 7.421875% |
| No look-ahead | Append or mutate only future bar data | All prior prefix values, signals, decisions, and equity points unchanged |
| Execution separation | Signal at C5 versus C6 open | Buy at 8, never 19; record separate signal and fill times |
| Open final position | End after C11 | Shares 4, average 18, unrealized -68, no forced close |
| Batch/stepwise | Same immutable dataset twice | Exact ordered decision/fill/equity result and dataset fingerprint match |
| Historical Yahoo | Bounded saved download at later checkpoint | Metadata, adjustment/timezone/gap policy, retrieval time, and snapshot recorded |
| Recorded | Saved Part 4.1 SQLite prefixes | Original order/revisions retained; future versions unavailable; pure replay count/hash unchanged |
| Live Yahoo | Existing Part 4.1 AAPL evidence | Existing capture only; no Part 4.2 live request or arithmetic result claimed |
| Mocked | Inject storage failures, future-access traps, network spies, and stale HTTP/socket frames | Rollback, no future reads, zero external calls, and retired updates rejected |
| Manual browser | Student operates saved configurations, account history, and backtest results | Keyboard-readable values, clear evidence labels, correct empty/warm-up/unavailable states, and screen-reader status review |
| Offline CI | Backend/frontend tests, lint/build, integrity, cleanup | No network, credentials, broker, or runtime SQLite dependency |

All expected values above are planning expectations. No new indicator, order, account, backtest, or browser feature has been implemented or claimed as observed.

## Approved additive schema v2 design

All column families below are design notation that expands to SQLite TEXT/INTEGER columns and the stated checks. They are not executed DDL. Each named primary/unique key has SQLite's corresponding index. Explicit indexes are listed per table.

## Existing boundary

The repository currently has one schema-v1 `observations` table. It retains immutable receipt-ordered IDs, source timestamps and units, UTC source/receipt times, selected source evidence, canonical fingerprints, and verified revision links. There is no existing account implementation. `ObservationStore` and `ReplayArchive` both currently require version 1. The normal replay path opens an existing rollback-journal database read-only, enables `query_only`, reconstructs current versions from receipt-order prefixes, and never records an observation.

Keep the original table, indexes, fingerprints, IDs, revision links, and its existing REAL price representation intact. Part 4.2 adds tables. It does not rewrite the Part 4.1 recording to change its numeric representation.

## Exact values and common column contracts

Use USD and whole shares for the first account. Source and mode stay explicit in every execution context. Reuse Python's standard-library `Decimal` and `Fraction`; add no dependency for accounting.

- `D(name)` expands to `name TEXT NOT NULL`. It stores a canonical, finite, plain base-10 decimal string. It contains no exponent, plus sign, surrounding whitespace, redundant trailing fractional zeros, leading integer zeros, or negative zero. Zero is `0`. Prices, submitted initial cash, cash movements, cash, market value, and equity remain finite decimals. Validate canonical form with Python and use a coarse SQL character/length constraint. Never use SQLite REAL arithmetic or `CAST(... AS REAL)` to perform accounting.
- `D?(name)` is the nullable form. The approved API bounds are indicator windows 1–500, order/position quantities 1–1,000,000 where positive quantities are required, initial cash up to $1,000,000,000, names up to 64 characters, and imported datasets up to 10,000 candles. A zero position/cash remains valid. These resource limits are approved.
- Convert a saved Part 4.1 price with `Decimal(str(stored_price))`. That is an exact decimal representation of the normalized value already saved by the project. It does not recover extra precision absent from the original REAL value. Preserve the linked observation for audit.
- `Q(name)` expands to `name_num TEXT NOT NULL, name_den TEXT NOT NULL`. They store canonical signed integer numerator and canonical positive integer denominator in lowest terms. Zero is `0/1`. Use `Fraction(Decimal(...))` for finite decimal input, then exact rational arithmetic for average cost, realized/unrealized P&L, percentage return, drawdown, and confirmed indicator comparisons. Partial sales retain the identical average-cost fraction.
- `Q?(name)` is the same pair with both columns nullable and `CHECK ((name_num IS NULL) = (name_den IS NULL))`. Unavailable values use SQL NULL and API null, never zero.
- For an unsigned integer string `x`, the exact SQL predicate is `length(x) BETWEEN 1 AND 1024 AND x NOT GLOB '*[^0-9]*' AND (x='0' OR substr(x,1,1) BETWEEN '1' AND '9')`. A signed numerator uses that predicate or a leading minus followed by the same predicate on `substr(x,2)`, excluding `-0`. Denominators use the unsigned predicate plus `x<>'0'`. A zero numerator requires denominator `1`. Python additionally enforces reduction by gcd, canonical decimal form, numeric bounds, and all cross-row accounting identities.
- The shared decimal SQL check is `length(x) BETWEEN 1 AND 128 AND x NOT GLOB '*[^0-9.-]*' AND length(x)-length(replace(x,'.',''))<=1 AND instr(substr(x,2),'-')=0 AND x NOT IN ('-','.','-.') AND substr(x,1,1)<>'.' AND substr(x,-1,1)<>'.'`. Python applies the stricter canonical/finite/sign/range validation. This CHECK intentionally does not claim to implement a complete decimal parser.
- The approved limit for bounded operations is 1,024 digits per rational integer and 128 characters per decimal. Enforce the limit before entering a write transaction or committing a transition. These are implementation resource bounds, not mathematical precision claims. A numeric-limit failure must leave all account state unchanged and report a safe reason.
- `UTC(name)` is canonical six-fractional-digit UTC TEXT, such as `2026-11-13T16:37:20.474437Z`. Validate timestamp syntax and UTC normalization in Python. Column checks require 27 characters and terminal `Z`.
- `HASH(name)` is TEXT with 64 lowercase hexadecimal characters. Fingerprints use canonical sorted JSON and SHA-256. Application validation checks lowercase hexadecimal content.
- UUID/request/context strings are TEXT, length 1 through 64, with an application-validated safe ASCII character set. Names are trimmed nonempty text, at most 64 characters. Symbols currently accept only `AAPL`. Intervals accept exactly `1m`, `5m`, `15m`, `1h`, and `1d`.
- Every new table is STRICT. Each connection enables `PRAGMA foreign_keys=ON`; writes use parameterized SQL and explicit `BEGIN IMMEDIATE` / COMMIT / ROLLBACK. Foreign keys use RESTRICT / NO ACTION, with no cascading observation deletion.

Exact account arithmetic uses fractions where division can repeat. A 50-significant-digit decimal view of a fraction may be supplied for inspection, explicitly documented as a rounded representation. The normal UI rounds monetary display to cents using ROUND_HALF_EVEN. Comparisons, affordability, state transitions, signal decisions, and stored exact values never consume that rounded representation.

Perform ledger arithmetic as exact fractions even for cash. A cash/price result with a terminating decimal is serialized exactly by integer scaling of its reduced denominator's factors 2 and 5, without a precision-limited Decimal division. Decimal parses the finite external string; its default context must not silently round intermediate cash values. Average cost and realized/unrealized quantities retain their reduced rational form whenever the decimal expansion repeats.

For an account with initial cash I, cash C, shares q, average cost a, cumulative realized P&L R, and usable mark m, the exact invariants are market value V=q*m, equity E=C+V, unrealized U=q*(m-a), and total P&L T=R+U=E-I. A buy sets a'=(q*a+n*p)/(q+n). A sale adds n*(p-a) to R, keeps a for remaining shares, and sets average cost unavailable when flat. A flat account has V=0 and U=0 even without a quote. An open account without a usable mark has null V/U/E/T while R remains known.

## Planned tables

`INTEGER PRIMARY KEY` below means immutable internal identity. Use AUTOINCREMENT for orders and fills when their IDs also establish stable acceptance/ledger order. Parenthesized column groups are explicit composite uniqueness constraints or foreign keys.

### 1. indicator_configurations

- `configuration_id INTEGER PRIMARY KEY` identifies one immutable payload version
- `configuration_key TEXT NOT NULL`, `configuration_version INTEGER NOT NULL CHECK(configuration_version>0)`
- `supersedes_configuration_id INTEGER NULL UNIQUE REFERENCES indicator_configurations(configuration_id)`
- `is_current INTEGER NOT NULL CHECK(is_current IN (0,1))`, `enabled INTEGER NOT NULL CHECK(enabled IN (0,1))`
- `request_id TEXT NOT NULL UNIQUE`, `request_hash HASH NOT NULL`
- `chart_key TEXT NOT NULL`, `name TEXT NOT NULL`
- `source_name TEXT NOT NULL`, `data_mode TEXT NOT NULL` in live/recorded/replay/synthetic/constructed/historical/backtest
- `symbol TEXT NOT NULL CHECK(symbol='AAPL')`, `interval TEXT NOT NULL` in the five supported intervals
- `indicator_type TEXT NOT NULL`, `settings_version INTEGER NOT NULL CHECK(settings_version=1)`
- `settings_json TEXT NOT NULL CHECK(json_valid(settings_json) AND json_type(settings_json)='object')`
- `created_at_utc UTC NOT NULL`
- `UNIQUE(configuration_key,configuration_version)`, index `(chart_key,configuration_id)`
- partial unique index `(configuration_key) WHERE is_current=1` and partial unique index `(chart_key,name) WHERE is_current=1`

Edits append a new immutable payload/settings version in one transaction and set the previous version's `is_current` projection to 0. A stale expected version returns conflict. Preserve all old payloads. New versions retain configuration_key and increment configuration_version. A request ID identifies that create/edit operation. Validate source/mode/chart identity as immutable within a key. Referenced configuration IDs never disappear.

The Python registry validates exact settings for each type. Initially SMA and rolling range each take a positive whole-number window and return a value or warm-up gap. New registry types can use validated settings without changing this table. The selected short/long SMA pair is validated as `short < long`; 5/20 are defaults. A pair can be sent with a value request and does not require another persistence table. Each saved instance retains its own settings. Calculated lines and markers remain reproducible output and are not stored as account facts.

### 2. paper_accounts

- `account_id INTEGER PRIMARY KEY`
- `creation_request_id TEXT NOT NULL UNIQUE`, `creation_request_hash HASH NOT NULL`
- `name TEXT NOT NULL`, `currency TEXT NOT NULL CHECK(currency='USD')`
- `state TEXT NOT NULL CHECK(state IN ('active','archived'))`
- `supersedes_account_id INTEGER NULL REFERENCES paper_accounts(account_id)`
- `created_at_utc UTC NOT NULL`, `archived_at_utc UTC NULL`
- `source_name TEXT NOT NULL`, `symbol TEXT NOT NULL CHECK(symbol='AAPL')`
- `data_mode TEXT NOT NULL CHECK(data_mode IN ('live','replay','constructed'))`
- `context_id TEXT NOT NULL UNIQUE` generated by the backend
- `replay_start_utc UTC NULL`, `replay_end_utc UTC NULL`; both are present only for replay and end is strictly after start
- `initial_cash_dec D NOT NULL`, `cash_dec D NOT NULL`; both nonnegative, initial cash positive
- `realized_pnl Q NOT NULL`
- `last_processed_observation_id INTEGER NULL REFERENCES observations(observation_id)`
- `latest_executable_source_time_utc UTC NULL`, `evaluated_at_utc UTC NULL`
- `state_version INTEGER NOT NULL DEFAULT 0 CHECK(state_version>=0)` is the HTTP account projection version
- `UNIQUE(account_id,context_id)`, index `(state,account_id)`

The approved manual default is $1,000 USD, configurable within the stated limits. Scope is AAPL, whole shares, long-only, no margin, borrowing, shorting, commission, or slippage. An account's source, symbol, context ID, data mode, and replay range are immutable. This keeps live, constructed, and particular replay generations from sharing pending execution state. The account row is a transactionally maintained current-state projection whose initial cash and context are stored facts. At most one pending manual order exists per account. Assign a new state_version to each committed accepted-order/business-rejection/cancellation, fill transition, completed-candle valuation snapshot, and account archive/reset mutation. A fill and its snapshot share one version. Duplicate requests/events, pre-order rejections, and hold/wait consume no version. HTTP responses after committed actions and bounded GET refresh expose the current version. Ledger rows reproduce cash and realized P&L. No account notification WebSocket is required.

### 3. paper_positions

- `account_id INTEGER PRIMARY KEY REFERENCES paper_accounts(account_id)`
- `position_version INTEGER NOT NULL DEFAULT 0 CHECK(position_version>=0)`
- `symbol TEXT NOT NULL CHECK(symbol='AAPL')`
- `quantity INTEGER NOT NULL CHECK(quantity BETWEEN 0 AND 1000000)`
- `average_cost Q?`
- `last_fill_id INTEGER NULL` with composite FK `(account_id,last_fill_id)` to `paper_fills(account_id,fill_id)`
- `CHECK ((quantity=0 AND average_cost_num IS NULL AND average_cost_den IS NULL) OR (quantity>0 AND average_cost_num IS NOT NULL AND average_cost_den IS NOT NULL))`

Create exactly one position row with each account, initially flat at position_version 0. Increment this durable version exactly once when a committed fill changes the position. Quotes, valuation snapshots, order acceptance/rejection/cancellation, retries, hold/wait, and archiving do not increment it. Reset creates a new account/context and a new version-0 position while preserving the old row/history. The broader account state_version still sequences account events. Earlier quantities, cost basis, and position versions remain auditable through immutable fills and snapshots.

### 4. paper_orders

- `order_id INTEGER PRIMARY KEY AUTOINCREMENT`
- `account_id INTEGER NOT NULL`, `context_id TEXT NOT NULL` with composite FK to `paper_accounts(account_id,context_id)`
- `request_id TEXT NOT NULL`, `request_hash HASH NOT NULL`, `UNIQUE(account_id,request_id)`
- `symbol TEXT NOT NULL CHECK(symbol='AAPL')`
- `action TEXT NOT NULL CHECK(action IN ('buy','sell','close'))`
- `requested_quantity INTEGER NOT NULL CHECK(requested_quantity BETWEEN 1 AND 1000000)` for every stored buy, sell, or close order; close snapshots the full held quantity at acceptance
- `expected_position_version INTEGER NOT NULL CHECK(expected_position_version>=0)` records the immutable decision-basis position version
- `basis_context_json TEXT NOT NULL CHECK(json_valid(basis_context_json) AND json_type(basis_context_json)='object')`, `basis_context_hash HASH NOT NULL`; validated immutable evidence is described in the compatibility section
- `submitted_at_utc UTC NOT NULL`, `submitted_evaluation_time_utc UTC NOT NULL`
- `submitted_after_observation_id INTEGER NULL REFERENCES observations(observation_id)`
- `submitted_source_watermark_utc UTC NULL`
- `status TEXT NOT NULL CHECK(status IN ('pending','filled','rejected','cancelled'))`
- `rejection_code TEXT NULL`, `resolved_at_utc UTC NULL`
- `UNIQUE(account_id,order_id)`, index `(account_id,status,order_id)`
- partial unique index `(account_id) WHERE status='pending'` enforces one pending manual order per account
- `CHECK ((status='pending' AND rejection_code IS NULL AND resolved_at_utc IS NULL) OR (status='filled' AND rejection_code IS NULL AND resolved_at_utc IS NOT NULL) OR (status IN ('rejected','cancelled') AND rejection_code IS NOT NULL AND resolved_at_utc IS NOT NULL))`. Rejection codes are safe bounded machine-readable enum values validated by the execution service.

Close snapshots the full positive quantity held at acceptance and stores it as requested_quantity. The browser omits a close quantity; the server resolves it inside the acceptance transaction. A fill uses exactly that stored quantity. It never expands to include shares acquired after submission. If holdings have fallen below the stored quantity, atomically reject with `position_quantity_unavailable` and create no partial fill. If holdings have grown in a deliberately injected test state, fill only the stored quantity and retain the excess shares.

Inside BEGIN IMMEDIATE, look up an existing account/request ID before stale-version and pending-order checks. The canonical request hash includes expected_position_version, action, submitted quantity when applicable, account/context, and the evidence fingerprint. An identical retry must resolve its recorded result even if an earlier fill has since advanced the position version. An identical accepted-request retry returns its original order/result even while pending; a conflicting payload returns `request_conflict` without changing it. Every new buy/sell/close request requires a nonnegative whole-number expected_position_version. Compare it atomically with paper_positions.position_version; a mismatch returns fixed `stale_position_version` (HTTP 409), with no order/fill or account mutation. Do not silently replace the caller's expected version. Then apply the existing one-pending-order guard: reject with fixed `pending_order_exists` when another order is pending. This is a pre-order business rejection with no new order/fill or account mutation. A close from flat similarly returns `no_position` before order insertion so no zero or invented close quantity is stored. Malformed quantities/symbols also create no order. Other validated business rejections with a resolved positive quantity may persist a rejected order, including insufficient cash and overselling. Hold and wait create no order and do not alter the pending order.

A pre-order rejection does not reserve a request ID. The interface uses a new ID for a deliberate later attempt, while retries of an accepted action keep its original ID. One full fill per accepted order remains the rule. The partial unique index and serialized transaction protect concurrent acceptance and restart recovery.

### 5. paper_fills

- `fill_id INTEGER PRIMARY KEY AUTOINCREMENT`
- `account_id INTEGER NOT NULL`, `order_id INTEGER NOT NULL UNIQUE`
- composite FK `(account_id,order_id)` to `paper_orders(account_id,order_id)`
- `observation_id INTEGER NOT NULL REFERENCES observations(observation_id)`
- `symbol TEXT NOT NULL CHECK(symbol='AAPL')`, `side TEXT NOT NULL CHECK(side IN ('buy','sell'))`
- `quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 1000000)`, `price_dec D NOT NULL` positive, `fees_dec D NOT NULL CHECK(fees_dec='0')`
- `source_time_utc UTC NOT NULL`, `receipt_time_utc UTC NOT NULL`, `executed_at_utc UTC NOT NULL`
- `cash_delta_dec D NOT NULL`, `cash_after_dec D NOT NULL`
- `position_after INTEGER NOT NULL CHECK(position_after>=0)`, `average_cost_after Q?`, `realized_pnl_after Q NOT NULL`
- `state_version_after INTEGER NOT NULL CHECK(state_version_after>0)`
- `position_version_before INTEGER NOT NULL CHECK(position_version_before>=0)`, `position_version_after INTEGER NOT NULL CHECK(position_version_after=position_version_before+1)`
- `UNIQUE(account_id,position_version_after)` preserves one position transition per full fill
- `UNIQUE(account_id,fill_id)`, `UNIQUE(account_id,state_version_after)`, index `(account_id,fill_id)`

One full fill per order in this scope. The linked original observation fixes the simulated execution evidence. Later revisions recalculate market-derived indicators/valuations when delivered; they never rewrite a past simulated fill. Duplication cannot create another fill because order_id is unique.

### 6. paper_pnl_snapshots

- `snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT`
- `account_id INTEGER NOT NULL REFERENCES paper_accounts(account_id)`, `symbol TEXT NOT NULL CHECK(symbol='AAPL')`
- `event_key HASH NOT NULL`, `event_type TEXT NOT NULL CHECK(event_type IN ('fill','completed_candle'))`, `UNIQUE(account_id,event_key)`
- `fill_id INTEGER NULL` with composite FK `(account_id,fill_id)` to `paper_fills(account_id,fill_id)`
- `observed_prefix_id INTEGER NULL REFERENCES observations(observation_id)`
- `evaluation_time_utc UTC NOT NULL`, `valuation_source TEXT NOT NULL`, `valuation_time_utc UTC NOT NULL`
- `interval TEXT NULL`, `candle_timestamp_utc UTC NULL`, `candle_is_complete INTEGER NULL CHECK(candle_is_complete IN (0,1))`, `candle_fingerprint HASH NULL`
- `valuation_price_dec D NOT NULL` positive
- `cash_dec D NOT NULL`, `position_quantity INTEGER NOT NULL CHECK(position_quantity>=0)`, `average_cost Q?`
- `position_version INTEGER NOT NULL CHECK(position_version>=0)` records the position valued by this immutable snapshot
- `market_value_dec D NOT NULL`, `equity_dec D NOT NULL`, `realized_pnl Q NOT NULL`, `unrealized_pnl Q NOT NULL`, `total_pnl Q NOT NULL`
- CHECK fill events have fill_id and source observation prefix; completed-candle events have candle context with completion 1 and no fill_id
- index `(account_id,snapshot_id)`

A fill event key identifies its immutable fill. A completed-candle event key hashes context ID, source, symbol, interval, candle timestamp, and the canonical completed-candle content fingerprint. Completed-candle snapshots apply while the account has an open position; fills also record the resulting flat state. Repeating the same event creates no row. A later delivered revision that changes the latest eligible valuation candle appends a new valuation row and retains the earlier row. Correcting an older candle updates its derived chart/indicator evidence at arrival, but cannot replace the current mark with an older price or rewrite earlier accounting rows. Select the latest usable mark in the revealed prefix and never move its pricing time backward. The recorded prefix says exactly which observations/revisions were known. Do not persist unavailable-price rows from ordinary GET requests; return explicit null valuation in account state until a valid fill/candle event supplies a mark.

### 7. historical_datasets

- `dataset_id INTEGER PRIMARY KEY`
- `origin_type TEXT NOT NULL CHECK(origin_type IN ('constructed','historical_yahoo','recorded_snapshot'))`
- `source_name TEXT NOT NULL`, `symbol TEXT NOT NULL CHECK(symbol='AAPL')`, `interval TEXT NOT NULL` in supported intervals
- `requested_interval TEXT NOT NULL`, `adjustment TEXT NOT NULL CHECK(adjustment IN ('unadjusted','adjusted','not_applicable'))`
- `source_timezone TEXT NOT NULL`, `normalized_timezone TEXT NOT NULL CHECK(normalized_timezone='UTC')`
- `requested_start_utc UTC NOT NULL`, `requested_end_utc UTC NOT NULL`, `first_candle_utc UTC NOT NULL`, `last_candle_utc UTC NOT NULL`
- `retrieved_at_utc UTC NULL`, `imported_at_utc UTC NOT NULL`
- `candle_count INTEGER NOT NULL CHECK(candle_count BETWEEN 1 AND 10000)`
- `content_hash HASH NOT NULL`, `provenance_hash HASH NOT NULL`, `UNIQUE(content_hash,provenance_hash)`
- `metadata_json TEXT NOT NULL CHECK(json_valid(metadata_json) AND json_type(metadata_json)='object')`
- `recorded_prefix_id INTEGER NULL REFERENCES observations(observation_id)`
- index `(symbol,interval,dataset_id)`

Metadata records request settings, yfinance/library version, missing-bar policy, calendar name/alias, volume interpretation, and whether this is a static corrected snapshot. Requested range and retrieval/import times remain separate. Content/provenance identity excludes the incidental import timestamp so the same imported snapshot can be recognized. A bounded Yahoo historical download is later evidence, separate from the Part 4.1 WebSocket recording. No historical request occurs in planning or routine tests.

### 8. historical_candles

- `dataset_id INTEGER NOT NULL REFERENCES historical_datasets(dataset_id)`
- `candle_index INTEGER NOT NULL CHECK(candle_index>=0)`, `PRIMARY KEY(dataset_id,candle_index)`
- `timestamp_utc UTC NOT NULL`, `end_time_utc UTC NOT NULL`, `available_at_utc UTC NOT NULL`
- `open_dec D NOT NULL`, `high_dec D NOT NULL`, `low_dec D NOT NULL`, `close_dec D NOT NULL`; all positive
- `volume INTEGER NULL CHECK(volume>=0)`, `is_complete INTEGER NOT NULL CHECK(is_complete IN (0,1))`
- `candle_fingerprint HASH NOT NULL`, `UNIQUE(dataset_id,timestamp_utc)`
- CHECK end strictly after start and available time at/after end for completed input

Validate ordered unique bars, OHLC bounds, session boundaries, count, and content hash before committing dataset plus candles in one transaction. Dataset rows/candles become immutable after import. The existing chart candle object still has its six fields; the extra import/completion fields are persistence metadata. Unknown volume stays NULL. Historical final bars cannot reconstruct the historical arrival of later vendor corrections; document that limitation instead of claiming tick-level point-in-time reconstruction.

### 9. backtest_runs

- `run_id INTEGER PRIMARY KEY`, `request_id TEXT NOT NULL UNIQUE`, `request_hash HASH NOT NULL`
- `dataset_id INTEGER NOT NULL REFERENCES historical_datasets(dataset_id)`, `UNIQUE(run_id,dataset_id)`
- `short_configuration_id INTEGER NULL REFERENCES indicator_configurations(configuration_id)`, `long_configuration_id INTEGER NULL REFERENCES indicator_configurations(configuration_id)`; null for direct run parameters, both present when saved SMA versions are selected
- `engine_version TEXT NOT NULL`, `status TEXT NOT NULL CHECK(status IN ('running','completed','failed'))`
- `short_window INTEGER NOT NULL CHECK(short_window BETWEEN 1 AND 499)`, `long_window INTEGER NOT NULL CHECK(long_window>short_window AND long_window<=500)`
- `initial_cash_dec D NOT NULL` positive and at most $1,000,000,000 through exact Python validation, `entry_quantity INTEGER NOT NULL CHECK(entry_quantity BETWEEN 1 AND 1000000)`
- `currency TEXT NOT NULL CHECK(currency='USD')`, `fee_dec D NOT NULL CHECK(fee_dec='0')`, `slippage_dec D NOT NULL CHECK(slippage_dec='0')`
- `created_at_utc UTC NOT NULL`, `finished_at_utc UTC NULL`, `failure_code TEXT NULL`
- terminal summaries nullable until completed: `final_cash_dec D?`, `final_quantity INTEGER NULL CHECK(final_quantity>=0)`, `final_average_cost Q?`, `realized_pnl Q?`, `unrealized_pnl Q?`, `final_equity_dec D?`, `absolute_return Q?`, `percentage_return Q?`, `maximum_drawdown Q?`
- index `(created_at_utc,run_id)`

No backtest run has a paper_account_id. Its state is independent of every manual account. Reuse the same pure accounting transition functions, with separate persistence adapters. Summaries are reproducible projections of this immutable dataset, versioned engine/settings, decisions, fills, and equity rows. Identical request retries return the same run; new request IDs may intentionally repeat the same experiment.

### 10. backtest_decisions

- `decision_id INTEGER PRIMARY KEY`, `run_id INTEGER NOT NULL`, `dataset_id INTEGER NOT NULL`
- FK `(run_id,dataset_id)` to `backtest_runs(run_id,dataset_id)`
- `candle_index INTEGER NOT NULL`, FK `(dataset_id,candle_index)` to `historical_candles(dataset_id,candle_index)`
- `signal_time_utc UTC NOT NULL`, `information_prefix_index INTEGER NOT NULL CHECK(information_prefix_index=candle_index)`
- `short_sma Q?`, `long_sma Q?`, `previous_side TEXT NULL`, `current_side TEXT NULL`, side values below/above
- `signal TEXT NOT NULL CHECK(signal IN ('none','up','down','warmup'))`
- `action TEXT NOT NULL CHECK(action IN ('buy','close','hold','wait','skip'))`, `reason_code TEXT NOT NULL`
- `candle_fingerprint HASH NOT NULL`, `settings_hash HASH NOT NULL`, `information_json TEXT NOT NULL CHECK(json_valid(information_json) AND json_type(information_json)='object')`
- `UNIQUE(run_id,candle_index)`, `UNIQUE(run_id,decision_id)`, index `(run_id,candle_index)`

Record each completed-candle evaluation, including warm-up, same-side/no-signal, rejected/skipped decisions. Supporting evidence includes only the revealed completed-candle prefix, its current indicator inputs/settings, and current account state. No decision reads the next candle. Equality preserves previous non-equal side; first comparison produces no crossover.

### 11. backtest_orders

- `order_id INTEGER PRIMARY KEY AUTOINCREMENT`, `run_id INTEGER NOT NULL`, `decision_id INTEGER NOT NULL`
- composite FK `(run_id,decision_id)` to `backtest_decisions(run_id,decision_id)`
- `symbol TEXT NOT NULL CHECK(symbol='AAPL')`, `action TEXT NOT NULL CHECK(action IN ('buy','close'))`, `requested_quantity INTEGER NOT NULL CHECK(requested_quantity BETWEEN 1 AND 1000000)`; a close snapshots the position at the signal's order acceptance
- `signal_time_utc UTC NOT NULL`, `submitted_after_candle_index INTEGER NOT NULL`
- `status TEXT NOT NULL CHECK(status IN ('pending','filled','rejected','unfilled'))`, `reason_code TEXT NULL`
- `UNIQUE(run_id,decision_id)`, `UNIQUE(run_id,order_id)`, index `(run_id,status,order_id)`
- partial unique index `(run_id) WHERE status='pending'`

The decision identity is the stable internal order request key. Resolve/reject the prior pending order at the next eligible bar before processing a new action. There is at most one pending strategy order. Its close quantity is fixed at acceptance and is rechecked without partial fills. The last-candle order becomes `unfilled` with reason `no_next_candle` when the run completes. No artificial final liquidation occurs.

### 12. backtest_fills

- `fill_id INTEGER PRIMARY KEY AUTOINCREMENT`, `run_id INTEGER NOT NULL`, `order_id INTEGER NOT NULL UNIQUE`, `dataset_id INTEGER NOT NULL`
- composite FKs `(run_id,order_id)` to `backtest_orders(run_id,order_id)` and `(run_id,dataset_id)` to `backtest_runs(run_id,dataset_id)`
- `candle_index INTEGER NOT NULL`, FK `(dataset_id,candle_index)` to `historical_candles(dataset_id,candle_index)`
- `side TEXT NOT NULL CHECK(side IN ('buy','sell'))`, `quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 1000000)`
- `price_dec D NOT NULL` positive, `fees_dec D NOT NULL CHECK(fees_dec='0')`
- `signal_time_utc UTC NOT NULL`, `execution_time_utc UTC NOT NULL`, `execution_observed_at_utc UTC NOT NULL`
- `cash_after_dec D NOT NULL`, `position_after INTEGER NOT NULL CHECK(position_after>=0)`, `average_cost_after Q?`, `realized_pnl_after Q NOT NULL`
- `UNIQUE(run_id,fill_id)`, index `(run_id,fill_id)`

The service checks that this is the first eligible later completed candle index, and price equals its open. Signal and fill have separate event references/times. Adjacent bars may share a boundary timestamp: the signal candle closes at the same clock instant that the next candle opens. Enforce later candle identity/index, not an incorrect strict timestamp inequality. With completed-bar input, the engine consumes the next bar's open for prior pending execution before revealing that bar's high/low/close to indicator logic. `execution_observed_at_utc` records the imported completed bar's availability time. This is a bar-based simulated fill assumption.

### 13. backtest_equity_points

- `run_id INTEGER NOT NULL`, `dataset_id INTEGER NOT NULL`, `candle_index INTEGER NOT NULL`, `PRIMARY KEY(run_id,candle_index)`
- composite FKs `(run_id,dataset_id)` to `backtest_runs(run_id,dataset_id)` and `(dataset_id,candle_index)` to `historical_candles(dataset_id,candle_index)`
- `event_key HASH NOT NULL`, `UNIQUE(run_id,event_key)`
- `valuation_time_utc UTC NOT NULL`, `valuation_price_dec D NOT NULL` positive, `candle_is_complete INTEGER NOT NULL CHECK(candle_is_complete=1)`
- `cash_dec D NOT NULL`, `quantity INTEGER NOT NULL CHECK(quantity>=0)`, `average_cost Q?`
- `market_value_dec D NOT NULL`, `equity_dec D NOT NULL`, `realized_pnl Q NOT NULL`, `unrealized_pnl Q NOT NULL`, `total_pnl Q NOT NULL`
- `peak_equity_dec D NOT NULL`, `drawdown Q NOT NULL`

Emit one point after prior pending execution and this completed candle's close mark. Peak starts at initial cash. Drawdown is `(peak-equity)/peak`, computed exactly, with maximum over points. Final equity uses the final completed close and leaves any holding open. The run's exact return is equity minus initial cash and percentage return is that difference divided by initial cash times 100.

## Pending-order eligibility and atomic execution

The server owns the execution context. A browser cannot submit an arbitrary saved observation ID to obtain a fill. On order submission, acquire the account/stream lock, take the actual current stream prefix and latest executable source-time watermark, and persist those values with the accepted order. Use receipt order/immutable observation IDs as the progression authority; wall-clock timestamps alone cannot make a replayed or late event newly eligible.

For live/constructed observation execution, the next eligible event must match the account source/symbol/context, be delivered after submission, have ID greater than `submitted_after_observation_id`, and be a finite positive usable price. A verified correction (`revision_of` present) is a correction to an earlier event and cannot execute a new pending order. An independent late observation with source time below the account/order source-time watermark also cannot execute it. Ambiguous independent observations at the same source time remain distinct, and the next receipt-ordered one may qualify. Retain every event in observations and advance the context cursor even when it is ineligible for execution.

The approved 120-second receipt-relative freshness rule applies only to live/constructed manual execution evidence. Compare source time with that event's original backend receipt time, not browser time or restart wall time. A future-source timestamp is ineligible under this live/constructed usability check. Replay does not apply this freshness limit and never compares historical events with the current wall clock. It advances its logical receipt-order clock using immutable observation IDs, original times, and the revealed prefix. Empty or otherwise ineligible input leaves the order pending.

In a simulated replay context, only the account's actively revealed receipt prefix may drive execution. Rows that already exist later in SQLite are unavailable until advanced by that same context. Existing replay pause/speed cannot change results. Replay reset creates a new execution context/account generation rather than rewinding an existing ledger. The original pure replay route remains separate and read-only.

Process a qualifying event and the account's single pending order within one `BEGIN IMMEDIATE` transaction. Recheck account active state, cash, holdings, context, cursor, request identity, status, and the stored positive quantity. The same account/action service owns validation, acceptance, and fill processing for all callers. Insert one immutable full fill, update cash/position/average cost/realized P&L and order status, insert the fill P&L snapshot, advance position_version once, record its before/after values, and advance state_version together. Commit all of these changes atomically; a rollback advances neither version. Insufficient cash or unavailable stored close/sell quantity rejects atomically without a fill. Persist the cursor even when no order fills. Any failure rolls back the transition. Return committed state over HTTP and refresh bounded state/history GETs after actions. Unique request, pending-account, order-fill, snapshot-event, and version keys support safe retries and restart recovery. Existing market/replay WebSocket behavior remains unchanged.

The shared accounting core is pure and provider independent. Backtests call the same transition rules but persist into the backtest tables, never `paper_*`. Backtest decision/fill/equity writes for one candle event commit together. A run failure preserves explicitly failed partial history and cannot masquerade as completed results.

## Forward-only migration and read compatibility

The original ignored `backend/data/observations.sqlite3` is the protected Part 4.1 capture. Its schema remains version 1 and its documented SHA-256 remains `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. It must never be migrated or modified during normal development. Part 4.1 replay continues to open this original version-1 database read-only with query_only. Ordinary startup, health/history GETs, and replay must never auto-migrate it.

1. Migration implementation and automated checks operate on disposable byte-for-byte copies. Verify each copy's count and SHA-256 against its source before any write, and compare the original capture's hash/count again afterward. Use generated disposable v1 fixtures for deterministic CI; the private recording is not a CI input. Local copy-based evidence may use the ignored capture through an explicitly verified disposable copy.
2. Before any separately authorized runtime migration, create an ignored archival copy and verify its bytes/count/hash against the original. Record both original and archival hashes. Create a separate writable target, for example `backend/data/part-4-2.sqlite3`, verify its pre-migration hash, and explicitly migrate only that copied target. Record the resulting v2 hash separately. The original and archival copies stay unchanged. No runtime migration is performed here.
3. The migration command must reject a target resolving to the protected original path, its same-file/hard-link alias, or the preserved archive. Resolve/canonicalize paths and verify source/target identity before opening a writable connection. The browser never chooses arbitrary database paths. Require the separately configured v2 path for Part 4.2 writes.
4. On the copied target, enable foreign keys, preserve rollback-journal mode, and inspect user_version before DDL. Version 2 is an idempotent no-op after required table-signature validation. Unsupported versions fail before changes. There is no downgrade.
5. For a supported v1 target, create the new tables/indexes inside one BEGIN IMMEDIATE, set user_version=2 last, then COMMIT. Add no sample account/trade/dataset/run. Any failure rolls back schema and version together. Fresh disposable databases may explicitly initialize the existing observation schema followed by v2 additions in the same transaction.
6. Coordinate ObservationStore and ReplayArchive compatibility as `{1,2}` for the unchanged observation contract. Trading writers require 2 and the explicit copied target. A v1 writer never auto-upgrades. Original Part 4.1 replay retains its default original path, read-only mode, and query_only. Tests cover v1/v2 and unsupported versions without modifying the original.
7. Compare every copied observation column/row, ID, fingerprint, sqlite_sequence, revision link, and observation index before/after migration. Run integrity and foreign_key_check. Migration changes the copied file's whole-file hash even when observations are identical. Never claim that a migrated hash matches the original capture.

## Pure replay, trading, and reset isolation

Pure Part 4.1 replay remains read-only on the original v1 capture, with unchanged count/hash guarantees, no account writes, no provider calls, and the existing rollback-journal/sidecar refusal. Compatible v2 archive playback is also read-only when used. Part 4.2 writable runtime and replay-trading contexts use the explicitly copied/migrated v2 database. Its copied observations and paper_* foreign keys remain inside that same v2 file; there are no cross-file foreign keys into the original. Tests verify unchanged observation rows while intentional account writes change only the copied v2 database. Do not expect its whole-file hash to stay constant during account writes.

Replay trading uses only the actively revealed prefix of that v2 copy. Original timestamps/IDs retain their meaning, speed/pause do not change logical results, and reset creates a new account/context generation. The pure original replay remains a separate read-only operation. No routine test, reset, or startup may repurpose or delete the protected v1 recording.

Account reset takes a stable reset request ID and atomically archives the selected account, cancels its single pending order with `account_reset`, and creates a new account/position/context with chosen starting cash. Keep old balances, fills, cost basis, P&L history, and the reset link. Reset creates no close fill and deletes no observation. Identical reset retries return the same new account; conflicting requests fail without changes. A backtest reset creates a new run and preserves old runs/datasets/manual state. No reset endpoint accepts a filesystem path or deletes a database.

## Required migration/account checks

- Verify disposable v1 copies byte-for-byte before migration, then migrate only the copies. Preserve every observation value/identity. Verify the protected original and archival hashes/counts remain unchanged, refusal of original/same-file aliases, and read-only v1/v2 playback. CI uses generated fixtures and their verified byte-for-byte copies.
- Migration reopens idempotently; an injected DDL failure rolls back everything; unsupported versions and malformed schema signatures refuse safely.
- Account examples remain exact at every event: $1,000 → buy 4@$100 → cash600/qty4; mark110 → unrealized40; sell1@$110 → cash710/qty3/realized10/unrealized30; mark95 → unrealized−15/total−5; close3@$105 → cash1025/qty0/realized25/total25.
- Use a repeating weighted-average example to verify exact fractions, unchanged average on partial sales, and `realized + unrealized = equity - initial_cash` without tolerance-based conservation.
- Duplicate same-body order/reset requests return the original result; conflicting IDs, insufficient cash, oversell, invalid quantity, and unsupported symbol leave valid prior state intact.
- Persisted-before-publish execution, rollback injection, concurrent submissions, duplicate event processing, and backend restart preserve exactly one fill per order and one snapshot per event.
- Late events and verified corrections cannot backfill a pending execution; equal-time independent events retain receipt order; later revisions change a new valuation snapshot only after their prefix is revealed.
- Backtests preserve separate signal/fill evidence, fill only on a later candle's open, leave a final pending order unfilled, retain an open final holding, and produce equal batch/stepwise results with no future-candle access.

These decisions and bounds are approved. This foundation checkpoint performs no implementation, migration, provider connection, dependency change, or CI behavior.

## Planned API and interface contracts

These approved HTTP contracts guide later implementation checkpoints. The current three HTTP routes and two read-only WebSocket routes keep their Part 4.1 behavior. Use the same FastAPI application factory, local-origin policy, bounded public errors, UTC parsing, SQLite transactions, and Vue request/socket generation checks.

| Planned route | Request and response |
| --- | --- |
| `GET /api/indicators/types` | Registry entries for `sma` and, after SMA verification, `rolling_range`, with validated setting fields, price units, warm-up behavior, and completed-candle input requirement. |
| `GET /api/indicators/configurations` | Bounded saved configurations for one chart key, source, symbol, and interval. Return immutable configuration/version identifiers, names, settings, and enabled state. |
| `POST /api/indicators/configurations` | Stable request ID, chart key, type, name, source/symbol/interval, and settings. Persist only validated configurations. Duplicate identical requests return the existing result. |
| `PUT /api/indicators/configurations/{id}` | Expected configuration version plus new settings/name/enabled state. Create an auditable new version, reject stale edits, and preserve versions referenced by prior decisions. |
| `GET /api/indicators/values` | Configuration versions, source/symbol/interval, bounded UTC range, and available receipt cutoff or replay cursor. Return timestamped confirmed values/warm-up gaps, retained side, crossover evidence, candle completion/coverage, and exact calculation context. |
| `POST /api/paper/accounts` | Stable request ID, label, USD starting cash, and explicit market context. Return a clearly labeled simulated account with its ID and version. Default cash is $1,000. |
| `GET /api/paper/accounts` and `GET /api/paper/accounts/{id}` | Bounded account list and consistent cash/position/valuation/P&L snapshot, including context, pending-order count, account state_version, and position_version. |
| `POST /api/paper/accounts/{id}/actions` | Discriminated `buy`, `sell`, `close`, `hold`, or `wait`. Buy/sell require a positive integer quantity and stable request ID. Every buy/sell/close includes expected_position_version and bound evidence identity. All callers use the same account/action service; a new stale version returns stale_position_version without mutation. The client omits a close quantity; the server snapshots/stores the positive held quantity atomically at acceptance and rechecks that exact quantity at fill. One pending order blocks new buy/sell/close requests with `pending_order_exists`; accepted-request retries are resolved first. Hold/wait are read-only no-ops and create no order. Return pending/rejected/unchanged plus a safe reason and original request/order identity. |
| `GET /api/paper/accounts/{id}/orders/by-request/{request_id}` | Retrieve the recorded order outcome and linked fill IDs by the original stable request ID before any retry after an ambiguous response. Return original request/evidence/version basis separately from current account/position versions. A 404 means no recorded order was found, not permission to invent a new request ID. |
| `GET /api/paper/accounts/{id}/orders` | Cursor-paginated order history with pending/rejected/filled state, quantity, request/submission context, and safe rejection reason. |
| `GET /api/paper/accounts/{id}/fills` | Cursor-paginated fills with order link, execution price/quantity, original observation evidence, submission/execution/source/receipt times and valuation completion. Signal/fill/availability times belong to backtest history. |
| `GET /api/paper/accounts/{id}/pnl` | Immutable P&L history and unavailable-value fields, with valuation source/time/completion and event identity. |
| `POST /api/paper/accounts/{id}/reset` | Explicit confirmed reset creates a new account ID with the selected starting cash and retires the old context. Preserve the old ledger and all recorded market observations. Never delete the runtime database. |
| `GET /api/backtests/datasets` | Saved constructed or historical snapshot metadata, adjustment policy, symbol/interval/UTC range, count, retrieval/import time, and content hash. This GET performs no network download. |
| `POST /api/backtests/datasets/import` | Later explicit local snapshot import using bounded parsed data and provenance. Content/provenance hashes provide idempotency. Validate OHLC, uniqueness, ordering, completion, and metadata before one transaction. No arbitrary filesystem path or URL supplied by the browser. |
| `POST /api/backtests` | Dataset ID/hash, SMA windows, initial cash, whole-share quantity, and stable request ID. Execute the bounded run over at most 10,000 completed candles, returning the run ID and completed/failed state. Retain any partial failed-run evidence with a safe failure reason. No worker, queue, or notification socket is required. GETs retrieve stored state/results. An empty selection returns a clear empty result without creating a dataset/run. Completed insufficient-history runs retain warm-up decisions and zero trades. Defaults are 5/20, $10,000, and 10 shares. |
| `GET /api/backtests` and `GET /api/backtests/{id}` | Bounded prior-run list and immutable settings, dataset provenance, summary metrics, open position, and any unfilled final order. |
| `GET /api/backtests/{id}/decisions`, `/orders`, `/fills`, `/equity` | Bounded, cursor-paginated decision evidence, ledger history, equity curve, and drawdown values. Tie rows to the run and market-event sequence. |

Use 422 for malformed selections/quantities/settings, 404 for unknown opaque IDs, 409 for conflicting idempotency keys or stale versions, and 503 for unavailable storage. A validated request with resolved positive quantity may persist a business-rejected order. Pending-order conflicts, stale expected position versions, and close-from-flat are pre-order rejections with fixed codes and no row. Return these as HTTP 409 business outcomes with a null order ID. An accepted order can also become rejected at fill when its atomic cash/holding check fails. Neither rejection changes cash or holdings. Never return exception text, SQL, provider payloads, credentials, or local paths.

Approved resource bounds are 1–500 candles per indicator window, `short < long`, 1–1,000,000 shares, initial cash greater than zero and at most $1,000,000,000, names of 1–64 printable characters, UUID request IDs, page sizes of 1–100, AAPL only, and the existing five intervals. Backtests use at most 10,000 validated completed bars per immutable dataset/run. Reject booleans, fractions, NaN/infinity, and unsupported symbols. A replay values request retains the existing 24-hour/1,000-selected-observation/4,000-context limits. These limits are approved design requirements; current endpoints are unchanged.

### HTTP scope and deferred notifications

Keep `/api/market-feed` and `/api/replay/stream` unchanged and compatible, including message fields, lifecycle, read-only replay behavior, and stale-frame safeguards. Add no indicator/account/backtest payloads or commands to those contracts. Fetch indicator values through bounded HTTP using the current market/replay context and revealed cursor. Refresh account state/history after committed HTTP actions and when relevant existing market/replay events advance. All decisions and execution remain backend-owned; the browser never preloads future replay rows.

HTTP is sufficient for required configurations, account actions/state/history, and bounded backtest execution/results. Proposed `/api/paper/events` and `/api/backtests/{id}/events` notification WebSockets are deferred enhancements. They may be considered only if later testing demonstrates that committed-action HTTP refresh cannot satisfy the required interface. Their absence must never block Part 4.2 completion. No notification protocol, extra runtime stream, or account/run event-log table is required now.

Abort retired HTTP requests, preserve existing socket retirement, and reject responses with mismatched account/run/dataset/configuration/selection generation or stale account version. Reset creates a new generation and cannot revive old replay commands. Keep existing local-origin checks, bounded responses, and safe errors. After a timeout/lost response, retrieve the recorded outcome by its original stable request ID before retrying. If unresolved, retain that ID and immutable payload; never infer a second order or silently refresh expected_position_version. An identical retry returns the recorded outcome, including after a fill advanced the current version. Conflicting reuse returns request_conflict. Historical order results never overwrite current account/chart state; fetch the current projection separately and reject mismatched symbol, interval, account, replay generation, dataset, snapshot, or position version.

### Vue sections

Reuse `CandleHistory.vue`, its inspector, and Lightweight Charts. Add SMA lines and a legend, labeled short/long controls, named indicator configurations, confirmed crossover markers, and a current confirmed signal readout. Every marker has a corresponding keyboard-readable timestamp/value table. Warm-up is `Unavailable` with the required count and current completed count. Preserve zero as a known value. A forming candle has no confirmed indicator point or order action derived from it. Part 4.2 omits provisional forming-candle previews.

Provide a `Simulated account — no real orders` section with starting cash, cash, holdings, average cost, realized/unrealized P&L, market value, equity, and valuation provenance. Buy/sell quantity controls and close/hold/wait buttons are keyboard-operable. Show pending, rejected, and filled orders with request IDs and safe reasons, plus fill/P&L history. A pending request keeps its stable ID across retries. While it is pending, explain why new buy/sell/close actions are unavailable and retain keyboard-readable hold/wait no-ops. Show the fixed accepted close quantity. Server-side transaction checks and the partial unique index enforce the guard independently of disabled buttons. Bind the submitted form to its account/context, evidence, and expected position version. On a stale version, refresh and require review of the changed position rather than silently resubmitting. Refresh HTTP state/history after committed actions.

Provide a separate `Historical backtest — simulated` section with saved dataset, SMA windows, initial cash, and quantity. Results include the equity curve and an equivalent table, trade history with signal/fill/availability times, skipped/rejected actions, and unfilled orders. Show empty, warm-up, insufficient-history, unavailable-price, storage failure, stale-edit, and failed-run states. Missing valuation is a labeled null, never zero or a fabricated fresh price. Status regions announce meaningful state changes and avoid repeated per-tick interruptions. Visible focus, native labels, sensible tab order, and readable chart alternatives are acceptance requirements.

## Historical snapshot and reproducibility plan

Routine checks use clearly labeled constructed fixtures. A later, separately authorized demonstration will make one bounded historical yfinance retrieval for AAPL daily bars over a fixed completed date range, proposed as November 1, 2025 through November 1, 2026 exclusive. Use unadjusted OHLC (`auto_adjust=False`), regular sessions only, and record the exact adjustment choice, provider/library versions, requested/actual interval and range, currency, exchange timezone, retrieval UTC time, and returned counts. Unadjusted data can contain corporate-action discontinuities. The simulation does not credit dividends or model split-adjusted holdings, and results must disclose that limitation.

The future retrieval has one operator invocation, no operator retry, a short per-request timeout, and a proposed 20-second overall job bound. yfinance may issue multiple internal HTTP requests, so record observed request counts and sanitized outcomes without claiming one HTTP request per invocation. Keep provider transport data and cookies out of logs and saved evidence. This is a historical HTTP observation, distinct from Part 4.1's live Yahoo WebSocket subscription. This foundation checkpoint performs no Yahoo request.

Validate finite positive OHLC with proper bounds, nonnegative known or null volume, one canonical candle per timestamp, and exchange-aligned UTC open/completion times. Convert daily exchange-local labels to the scheduled session open in UTC, including DST and early-close completion times. Reject conflicting duplicate bars and malformed data instead of silently choosing one. Preserve missing bars and report gaps, expected/observed counts, and incomplete coverage. Do not forward-fill prices, fabricate volume, or include an unfinished final session. Source timezone and raw provider time labels remain auditable metadata.

Store or export the validated candle snapshot and metadata with a SHA-256 content hash before backtesting. A run pins that dataset version and never redownloads it. Changing bars or adjustment policy creates a new dataset/run. Calculations are sequential over the pinned snapshot, and future bars cannot affect prior decisions. The historical download path is outside the routine test and clean-checkout default path. A short Part 4.1 recording cannot supply a 20-completed-candle daily demonstration, so warm-up/insufficient history must be explicit.

## Verification and CI rollout

Implement each approved step with the exact instructor and constructed expectations in this plan. Keep the independent oracle outside production imports. Verify every SMA value and warm-up gap, the side retained through equality, initial-equal and equal-then-first-side cases, and crossover markers. Compare complete batch output against each prefix exposed by incremental/replay input. Include forming-candle exclusion, absence of provisional-preview controls, visible partial coverage, late arrivals, and corrections arriving after a prior decision.

Exercise zero/negative/fractional/boolean windows and quantities, unsupported symbols, no price, insufficient cash at submission/fill, oversell, close on an empty position, duplicate identical requests, conflicting reuse of a request ID, concurrent acceptance with one pending winner, restart after commit, and transaction rollback on injected failure. Compare cash and positions with fills and independently computed P&L after restart. Account events, fill events, and valuation snapshots must each remain idempotent. Price/valuation absence must not overwrite a known historical accounting row.

For backtesting, prove the eleven-bar table, a signal on the last bar with no fill, exact signal/fill/availability evidence, and final open-position valuation. Compare batch and one-event-at-a-time runs for every decision, fill, equity point, and summary value. Change or append only future bars and assert all prior prefixes remain unchanged. Use a spy source that fails on future-index access. A deliberately different next open must determine the execution price. Test repeated same-side signals, insufficient cash, gaps, missing OHLC, zero/unknown volume, and stable repeated dataset runs without writes to the manual account.

Use disposable verified byte-for-byte database copies for migration/writes; never write the original capture. Add migration tests for v1-to-v2 success, repeated opening, unsupported/future versions, injected mid-migration rollback, unchanged Part 4.1 observation IDs/fingerprints/rows, compatible recorder/archive readers, original/same-file path refusal, unchanged original/archive hashes, foreign keys, and integrity. Pure replay must retain the source archive hash/count before and after, including empty/reset runs. Backtest reset creates a new isolated run and leaves manual balances and original recordings unchanged.

Planned commands reuse the existing environment and tools. Backend discovery is `python -B -m unittest discover -s tests -v` from `backend/`, followed by `python -B -m pip check`. Use the existing `npm.cmd --prefix .\frontend run lint`, `run build`, bounded `run test:connection -- --global-timeout=120000`, and `audit --omit=dev` commands from the README. Keep the existing five browser tests and 13 focused cleanup checks, then add bounded offline Part 4.2 browser operations at their implementation checkpoint. Preserve the established per-test limits unless a new test requires a separately justified bound. No browser suite or backend feature test is claimed as newly implemented by this plan.

A future GitHub Actions workflow will use the approved Python/Node locks on a Windows runner with the Chrome channel, run deterministic backend/indicator/account/backtest tests, focused cleanup tests, Vue/browser tests, lint/build, database integrity checks, and final port/process cleanup on pushes. Installation may access official package registries. Application correctness tests must block external network/provider calls and assert zero Yahoo/broker/model calls. Use fixtures and disposable databases, never credentials or the ignored runtime recording. Upload only sanitized failure artifacts. Pin reviewed action revisions and runtimes, and fail clearly if Chrome or a locked runtime is unavailable. Any installation/dependency change follows the existing approval procedure.

For clean-checkout evidence, follow only the README on an isolated checkout with locked installs, default synthetic startup, fixture tests, saved configuration/account persistence, and replay's missing-database outcome. No ignored recording or developer cache may be required. The historical snapshot demonstration is a separate optional evidence path. Verify that all services stop on success and failure, no listeners remain on ports 8000/5173, no generated/private artifacts enter Git, and instructor prompt hashes remain unchanged. This checkpoint adds the CI and clean-checkout plan only.

## Approved final decisions and remaining checkpoint boundaries

The student approved the following decisions on December 1, 2026. Implementation, runtime migration, historical retrieval, and CI changes remain reserved for their later checkpoints. No new dependency is approved or required here.

| Decision | Approved choice and consequence |
| --- | --- |
| Manual default and instruments | $1,000 USD, AAPL only, whole shares, no borrowing/shorting, zero fees/slippage. Backtest demonstration defaults stay $10,000 and 10 shares. |
| Numeric representation | Decimal input with exact Fraction transitions and numerator/denominator storage for repeating results. Half-even cent rounding is display-only. The approved numeric caps reject overlarge computations atomically. |
| Resource bounds | Windows up to 500, quantities/positions up to 1,000,000, cash up to $1 billion, datasets up to 10,000 candles, and bounded names/pages as above. |
| Execution usability | The 120-second receipt-relative limit applies only to live/constructed manual evidence. Replay uses its logical receipt-order clock, with no historical-versus-current-wall-clock freshness test. Preserve source watermarks and correction/late-arrival evidence. |
| Order scheduling | One pending manual order per account, safe pending-order rejection, and idempotency lookup first. Close stores the positive acceptance-time position quantity, fills only that amount, and rejects atomically if unavailable. One full fill; no partial fills or volume-inferred liquidity. |
| Completion and corrections | Completed partial-coverage bars count with coverage visible. Only a newly completed decision event can generate a signal-derived action. Corrections update derived history at arrival and never create retroactive executions. |
| Persistence boundary | Protect original v1 capture permanently during development. Migrate only verified disposable copies; a later authorized runtime migration uses a verified ignored archive and separate v2 target. Preserve original read-only replay and all observation identities. Never equate original and migrated file hashes. |
| Reset | Archive/cancel the prior account context and create a new one. Keep prior accounting and observations. Backtest rerun creates a separate run and never changes a manual account. |
| Historical demonstration | One later bounded unadjusted AAPL daily download with saved provenance and corporate-action limitations. Routine tests stay offline. The precise range/timeout is reviewed at that checkpoint. |
| Preview and UI | Omit the provisional forming-candle preview for all Part 4.2. Add accessible numeric equivalents for lines, markers, P&L, equity, and trade evidence. |

Required API scope is HTTP only. Existing market/replay WebSockets stay unchanged; new notification sockets are deferred and do not gate completion. Next obtain the assigned SMA implementation checkpoint. This approved planning checkpoint changes no behavior and requires no dependency installation/change. Any later missing tool/package follows the approval procedure in [AGENTS.md](../AGENTS.md). Keep [AI-USE.md](../AI-USE.md) as the course disclosure. No application AI feature is introduced by this plan.

### Acceptance refinements for the first implementation

| Future deterministic check | Exact acceptance |
| --- | --- |
| One pending manual order | Accept one action, then reject another buy/sell/close with `pending_order_exists`, no new order/fill or balance mutation. Hold/wait remain no-ops. |
| Idempotency before pending guard | Identical retry returns the original pending order; conflicting payload under its accepted ID returns request_conflict. |
| Concurrent requests/restart | Two simultaneous new requests produce at most one pending order. The guard survives restart and is enforced by the partial unique index. |
| Acceptance-time close | Accept close while holding three shares and assert requested_quantity=3 immediately in SQLite and HTTP. Fill exactly three at the next eligible event. |
| Position changes before close fill | In isolated injected states, growing holdings cannot increase the stored close quantity. Shrinking below it atomically rejects with position_quantity_unavailable, preserving cash/holdings and creating no partial fill. |
| Flat close/schema | Return no_position with no inserted order. Stored close quantities are always positive NOT NULL; no fabricated or zero quantities. |
| Clock separation | Reveal a non-correction replay event after submission whose source time is at/after the source watermark but 240 seconds before its original receipt time. It must not be rejected on freshness grounds. Also prove current wall time does not affect replay. An equivalent live/constructed event is ineligible under the 120-second receipt-relative rule. |
| Database preservation | Original v1 stays byte-identical before/after copy migration, replay, account resets, and test runs. The pre-migration copy hash matches its source; migrated v2 has its own recorded hash. |
| Required HTTP interface | Configurations, values, actions, state/history, and bounded backtest results work without any new notification WebSocket. Reject delayed/retired HTTP generations. Existing market/replay protocol regressions stay unchanged. |

These extend the existing verification matrix; they are planned assertions, not tests executed by this documentation checkpoint.

## Part 4.3 compatibility informed by Activities 3–5

All three professor PDFs were read completely as reference material. Their implementation prompts do not authorize Part 4.3 work here. No OpenAI client/Agents SDK installation, key/.env change, Decision API, chat assistant, Scanner/Decision Agent, model-probability display, watchlist monitor, or automated agent trading is included. No OpenAI or Yahoo request occurs.

| Reference | Architectural guidance retained |
| --- | --- |
| [In-class Activity 3] Working with the Decision API, 14 pages, especially pp. 4–14 | A chart-image assessment and any returned choice probability are distinct from deterministic candle arithmetic and from execution. Missing/stale evidence and unavailable values remain explicit. |
| [In-class Activity 4] Building an Agent in the Trading App, 14 pages, especially pp. 3–6 and 11–14 | Future tools wrap existing functions and bind results to the selected immutable snapshot. Reuse services; reject delayed results for another context. |
| [In-class Activity 5] Coordinating Trading Agents, 15 pages, especially pp. 10–15 | The application validates evidence identity and owns action application. Recheck the decision's position version, record an action once, and look up ambiguous outcomes before retrying. |

Part 4.2 SMA signals, manual paper-account actions, and backtests are deterministic Python calculations. Never label them model decisions or assign model probabilities. A later Decision API result is an assessment only and cannot directly mutate an account. Its probabilities, if later introduced, belong to that returned assessment and are not a profit forecast. None are added to the Part 4.2 schema or interface.

Vue, any future Decision API handler, and any future agent must use the same backend account/action services. Future tools are thin adapters over the existing indicator, accounting, order, and fill functions. Only the application service validates and applies a simulated action. Backtests reuse the pure deterministic calculation/accounting rules with their separate ledger. Do not introduce another execution implementation.

Position identity uses `(account_id, context_id, position_version)`. Position version starts at zero and increases only with a committed fill. Account state_version is the broader account-event sequence, including accepted/rejected orders and valuations. Each buy/sell/close request supplies expected_position_version, which the accepted order preserves as its decision basis. Resolve existing request identity first, then validate a NEW request's expected version and existing context/pending/cash/quantity rules atomically. This ordering lets an identical retry after a completed fill return its original result. It never authorizes a second fill. Keep the fixed acceptance-time close quantity, one pending order, full-fill rule, stable request IDs, and atomic fill checks unchanged.

Bind every account-bound signal/action to immutable evidence: exact symbol, interval, source, data mode, replay generation/context, cutoff or observation watermark, candle/dataset fingerprint, configuration version, account ID, and position version. Persist accepted action evidence in basis_context_json/hash; retained signal evidence and bounded indicator responses carry the corresponding calculation context. Later replay advancement or revisions cannot replace its original basis. For a manual action with no configured indicator, dataset, or usable candle yet, retain explicitly null/not-applicable identities with availability reasons; the real account/context and expected position version remain mandatory. The context hash fingerprints those actual fields, not invented candle data. This preserves accepted orders pending their first eligible price. Standalone indicator calculations remain account-independent; their absent account context is explicit and cannot authorize an action until the application binds a real account/version. Backtest evidence uses its run and isolated simulated position context, never a manual account; its existing decision information_json retains the run-local position version, reproducible from that run's fills. Keep missing, stale, partial-coverage, and unavailable evidence explicit; do not fabricate IDs, prices, volume, freshness, or probabilities.

After timeout/lost response, use the original stable request ID to retrieve the recorded result before any retry. An identical request returns its original outcome; changed payload under that ID conflicts. A missing lookup or unavailable service leaves the outcome unresolved, without a new ID or automatic action. Reject delayed/mismatched symbol, interval, account, replay generation, dataset, snapshot, or position-version results for the current interface/account. Preserve any legitimate historical result as history and refresh current state separately.

For a future separately authorized mapping, validated LONG may request buy only when flat; EXIT may request close only when long. HOLD/WAIT create no order. SHORT remains unsupported and must return a safe unsupported-action outcome, never sell, close, or a short position. The application controls any later mapping and rechecks the current expected position version through the same service. This does not change manual valid actions or authorize any automated caller now.

| Planned deterministic verification | Required outcome |
| --- | --- |
| New request with stale expected_position_version | stale_position_version, zero order/fill/balance mutation. Wrong type/negative version fails validation. |
| Ambiguous response and identical retry | Lookup by original request ID first; identical retry returns the same order/fill even after position_version advanced. |
| Conflicting idempotency payload | Changed quantity, action, evidence, or expected version under an existing ID conflicts without mutation. |
| Delayed/mismatched result | Individually vary symbol, interval, account, replay generation, dataset, snapshot, and position version; reject current UI/action mutation. |
| HOLD/WAIT and unsupported SHORT | HOLD/WAIT produce no order; SHORT produces no account mutation and is never mapped to sell/close. |
| Future wrapper/service seam | Offline fake adapters and service spies prove the same service is called as manual actions, with identical validation, idempotency, and fill results. No SDK or model call is needed. |
| Durable version accounting | Creation starts at 0; each committed fill increments once; marks/rejections/no-ops/retries do not; rollback/restart/reset preserve the documented identities and both version roles. |

These are future deterministic assertions, not implemented tests or proof of any model/agent behavior. The approved implementation order, numeric examples, long-only scope, 13-table migration design/protected recording, HTTP guardrail, and Part 4.1 report boundary remain unchanged.
