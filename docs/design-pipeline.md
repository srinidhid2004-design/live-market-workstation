# Assignment 4.1 design pipeline

The instructor prompts, three-row synthetic CSV, and Prompt 01a governance and [AI disclosure](../AI-USE.md) documents exist today. [Instructor Prompt 2](../prompts/02-connect-vue-and-fastapi.md) verified the Vue button, Vite proxy on port 5173, and FastAPI route on port 8000 in installed Chrome. Both routes returned HTTP 200 and `{"status":"healthy"}` before and after the restart. The Vite proxy returned HTTP 500 during the intentional backend outage, and Vue displayed `Backend unavailable.`. See the [verification log](verification.md) for the console and shutdown results.

Prompt 3 adds a separate synthetic practice path. The instructor fixture at `prompts/data/sample-candles.csv` is copied byte for byte to `backend/data/sample-candles.csv`. The standard-library CSV loader validates the exact header and row width, normalizes UTC timestamps to `Z`, checks finite prices, OHLC bounds and nonnegative integer volume, rejects duplicate minutes, and sorts by timestamp. FastAPI returns a generic HTTP 500 if the file is unreadable or invalid. Each row represents one UTC minute for one instrument. Its timestamp is inclusive, and the next minute's start is excluded.

The Prompt 3 HTTP check returned three ordered candles. Each field matched the instructor fixture, and the health route still returned HTTP 200 with its exact body.

Prompt 4 adds a Vue chart for the synthetic practice path. The component fetches `/api/history` through Vite and converts each ISO UTC timestamp to Unix seconds for both Lightweight Charts series. The price candlesticks and volume histogram share a time scale in two stacked panes. The crosshair and keyboard-accessible selector both update the selected candle's UTC date, time, OHLC values, and volume. The panel labels the source as a synthetic one-minute sample and includes the TradingView attribution.

Prompt 05 installed and verified yfinance 1.8.0 and websockets 17.4 for the credential-free Python subscription. The restricted project shell failed to resolve `streamer.finance.yahoo.com` with Windows error 11001. The separate normal-PowerShell probe resolved DNS, opened the WebSocket, and reached its 25-second bound without a qualifying update. Prompt 08 implements the observation-to-chart path and keeps the synthetic CSV as the default source. Supplemental Prompt 08a verified actual AAPL receipt during a regular session and replayed the saved Yahoo observation offline. See the [bounded probe](verification.md#prompt-05---bounded-aapl-check) and [integrated evidence](verification.md#supplemental-prompt-08a---bounded-live-evidence).

```text
[Yahoo Finance live stream, AAPL]
              |
              v
[Python receiver, yfinance]
              |
              v
[Observation recorder]
              |
              v
[SQLite observations] ----> [Replay cursor over recorded observations]
              |                              |
              v                              v
          [Candle aggregation with UTC boundaries]
                             |
                             v
           [FastAPI HTTP history and WebSocket updates]
                             |
                             v
         [Vue candlestick and volume dashboard in browser]
```

| Stage | Behavior |
| --- | --- |
| Python receiver | The opt-in Yahoo source subscribes once to AAPL, captures UTC receipt time on frame receipt, and passes the decoded market fields to the existing normalizer. |
| Observation recorder and SQLite | The coordinator commits each accepted observation before recomputing candles. The recorder preserves identity, revisions, source and receipt order, and supplied volume fields. |
| Replay | Prompt 09 opens SQLite read-only and reconstructs candles from successive receipt-order prefixes. |
| Candle aggregation | Prompt 07 forms one-minute UTC candles from saved observations. Prompt 07A derives regular-session timeframes from a one-minute snapshot. Prompt 08 shares that path between provider-backed history and WebSocket updates. |
| FastAPI | Serve historical snapshots over HTTP and incremental changes over WebSocket. Include source, data mode, timestamps or age, feed status, and candle-completion status in the contract. |
| Vue | Render candlesticks and volume with TradingView Lightweight Charts. Display live, synthetic sample, recorded, or replay mode and distinguish freshness and feed availability separately. Keep the last observed data clearly timestamped when the feed goes stale or becomes unavailable. |

## Verification evidence

- For a bounded live subscription check, record the symbol, start and end times in UTC, whether the connection opened, and the observed result. For a received update, capture the price, source time, receipt time, and volume availability. Verify that an observation reaches SQLite and that a corresponding update appears in the dashboard.
- If a bounded attempt times out or disconnects, capture the duration, sanitized error or close reason if available, connection state, last-update time or its absence, and the visible feed status. Record receipt as unverified until an actual update arrives. Capture recovery if the feed resumes.
- For replay, confirm the displayed data is marked as replay and compare reconstructed candles with the stored observations. For CSV practice, label the sample as synthetic. Neither replay nor a synthetic run supplies the graded live-stream evidence.
- From a clean local start, verify the frontend reaches FastAPI, that the browser reports feed state, and that a stop and restart leaves stored observations available for replay.

Verified live provider volume mapping remains open. The project is educational and non-advisory.

## Prompt 06 observation identity and revisions

The receiver hands the recorder a normalized observation and selected decoded source fields for audit. It submits observations in arrival order and captures receipt time in UTC at the receiver boundary. The SQLite recorder preserves the original integer Unix source timestamp and its unit (`s`, `ms`, or `us`) and computes a UTC timestamp without floating-point conversion. It preserves provider volume field names and values as supplied, with missing fields left absent. A value alone does not establish the meaning of a volume field. Source evidence is limited to JSON market fields selected by the receiver. It excludes credentials and transport metadata.

The Yahoo adapter handles the decoded `PricingData` field names in the pinned yfinance release. It keeps source fields in an explicit allowlist, stores `day_volume`, `last_size`, `vol_24hr`, and `vol_all_currencies` separately as supplied, and interprets `time` as Unix milliseconds. The live trace verified preservation of the normalized source timestamp and cumulative `day_volume` evidence for observation 193. The Yahoo mapping to candle volume remains unverified. The database opens on demand, enables foreign keys on each connection, and serializes initialization and writes with explicit SQLite transactions. Default synthetic history stays independent of the recorder.

- SQLite assigns each stored version an immutable, increasing `observation_id`. The ID also serves as deterministic receipt order for accepted versions. The recorder does not reorder writes by timestamps. Source-time reads sort by normalized UTC and then by ID. The backend receipt clock value is retained separately.
- A SHA-256 fingerprint covers the canonical JSON of source name, ticker, original timestamp and unit, normalized numeric price, source volume fields, selected source fields, and the optional verified source event ID. Canonical JSON sorts object keys, removes insignificant formatting, and preserves array order and source-field value types. Backend receipt time and database-generated fields are excluded. A matching fingerprint returns the original ID without adding a row or changing its receipt time. A return to earlier values can create a distinct version when source evidence identifies a distinct correction, such as a provider revision sequence in the selected source fields.
- Only pass `verified_event_id` when source evidence shows that the same ID identifies the same correctable event. Its scope is source name and ticker. The recorder links new content for that ID to its latest stored version. A ticker and timestamp alone are insufficient, and uncertain provider identifiers can be kept in the selected source fields without setting `verified_event_id`. No Yahoo event ID has been verified in this project.
- Historical reads return every unique stored version, including earlier revisions. Exact repeats have no separate row. Current reads omit a row only when a stored revision points to it, so the latest stored version in each verified chain and every independent observation remain visible. Late independent observations remain available in both receipt order and source-time order.

## Prompt 07 observation-to-candle flow

The aggregator reads `ObservationStore.read(current_only=True, order="source")` once, selects a source and ticker, and groups that snapshot into half-open UTC minutes. SQLite orders equal source times by `observation_id`, the immutable receipt sequence. Open and close use the first and last prices in that order. High and low use all prices in the minute. The recorder excludes exact repeats and keeps ambiguous same-time observations independent. Only verified revision links replace a historical version in this calculation. Historical reads still expose all stored versions.

Each call rebuilds the source and ticker's candles from the current snapshot. A late observation or a correction can change OHLCV for a completed minute. A correction that moves an observation can affect both its old and new minute. A changed cumulative value can also affect a later minute that uses it as a baseline. The caller's explicit UTC evaluation time controls only `is_complete`, which becomes true at the next minute boundary. No candle is emitted for a minute without observations.

The caller identifies a verified cumulative field. The instructor fixture identifies `day_volume` as a cumulative session total for constructed data. Totals accept nonnegative integers and decimal digit strings, and are checked in source-time order starting with the most recent valid pre-minute baseline. Every row in the target minute needs a valid total and the observed sequence must be nondecreasing. Volume is the final total minus the baseline. Missing evidence or a decrease yields `None` (JSON `null`). The latest valid total can serve as the next baseline. The calculation never substitutes a `last_size` value or sums cumulative totals. Unknown live provider semantics leave the cumulative field unset.

## Prompt 07A regular-session calendar

The 40 installed distributions match the approved lock. With `exchange-calendars==4.13.2`, requesting `XNAS` for AAPL resolves to the library's shared `XNYS` U.S. equity schedule. This alias has no separate Nasdaq-specific exception schedule. The installed calendar returned 14:30–21:00 UTC for November 9, 2026, no session on Thanksgiving (November 26), and 14:30–18:00 UTC for the November 27 early close. The 09:30 New York open moved from 14:30 UTC on March 6 to 13:30 UTC on March 9 as the New York offset changed from UTC−05:00 to UTC−04:00.

The aggregation boundary is one current, availability-filtered candle per UTC minute. The synthetic history route uses each CSV row only after its minute ends. The saved-observation path can derive a minute in progress by choosing the latest revision received as of the display time, then excluding observations with later source times. Earlier versions remain auditable in SQLite. The aggregator uses one snapshot for all intervals and ignores minutes outside the regular session.

Intraday windows use whole interval offsets from the session open, with the last window clipped at the session close. Daily windows use that session's open and close. Missing minutes never shift a boundary. Each result uses first open, highest high, lowest low, last close, and the sum of observed minute volumes if all are known. Unknown constituent volume yields `null`. The envelope reports symbol, interval, evaluation time, and timestamp-keyed metadata separately from the six market-data fields. Coverage compares observed minutes with the scheduled count. Completion depends on the window's scheduled end, including early closes.

## Prompt 08 market feed WebSocket

FastAPI's lifespan owns a provider-independent coordinator. The default app loads the synthetic CSV. Provider-backed startup injects the observation iterator, the UTC clock, and a SQLite path. The lifespan starts one upstream task per application process for AAPL, even with multiple browser tabs. Shutdown cancels background work and closes the provider and downstream streams. The Yahoo source uses the pinned yfinance async WebSocket decoder with one subscription, a five-second connection timeout, and no resubscription or reconnect loop. The test-only provider can inject an outage and subsequently resume observations. Yahoo's cumulative-volume mapping is unset, so provider-backed Yahoo candles report unknown volume.

Each accepted observation is committed to SQLite before publication. The coordinator derives one-minute candles from current versions available at the supplied UTC evaluation time, and then uses the regular-session aggregation for the selected interval. Observations outside the calendar's supported range remain in SQLite and produce no candle. A repeat adds no row. A late observation or verified revision causes recalculation, including for a completed candle. Updates replace the chart row at the same timestamp or append a new timestamp. If a revision removes a candle, a fresh snapshot replaces the chart. The backend also updates completion at elapsed interval boundaries. Vue renders backend candles and never aggregates prices or volume.

### Protocol version 1

Connect to `/api/market-feed?symbol=AAPL&interval=1m`. `AAPL` and `1m` are defaults. The supported intervals are `1m`, `5m`, `15m`, `1h`, and `1d`. The server validates the selection before sending data. Connections are read-only and limited to local dashboard origins when the browser supplies an Origin header. The coordinator allows 16 clients per process, four queued batches per client, and at most 500 returned candles for a provider-backed selection. A slow client can receive a replacement snapshot. The route bounds subscription and message sends at five seconds.

Every message has `version`, `type`, `symbol`, `interval`, `source`, `data_mode`, `backend_status`, `feed_status`, and `as_of`. `data_mode` identifies the data source, and `feed_status` conveys freshness and availability. `observation_id`, `source_time`, and `receipt_time` identify the last newly persisted observation in the publication context. A completion-only update or a batch of changed candles can reuse that context. The fields may be `null` before the first row. `latest_source_time` is the latest source timestamp observed so far. `age_seconds` is the nonnegative whole-second difference between that timestamp and backend UTC evaluation time, or `null` when there is no source observation. A late observation can have an earlier `source_time` than `latest_source_time`.

| `type` | Additional fields and behavior |
| --- | --- |
| `snapshot` | `candles` and parallel `metadata` arrays for the selected interval. This uses the same history calculation as `/api/history`, evaluated at the snapshot's `as_of`. A later snapshot replaces the chart. |
| `candle_upsert` | One `candle` and its `metadata`. Insert or replace by candle timestamp. |
| `feed_status` | Current feed context, sent about every two seconds when there is no candle change. |
| `error` | A fixed safe `code` and `message`. Invalid subscriptions, capacity limits, and read-only violations close the socket. History errors are reported without payloads, paths, or exception details. |

Every candle contains exactly `timestamp`, `open`, `high`, `low`, `close`, and `volume`. Candle metadata carries the matching `timestamp`, `coverage`, `observed_minutes`, `expected_minutes`, and `is_complete`. Completion describes the interval boundary. Coverage describes how many scheduled minutes contributed. Synthetic HTTP history retains its existing response shape. Provider-backed HTTP history adds `source` and `data_mode` to the response envelope.

| Status | Meaning |
| --- | --- |
| `connecting` | The upstream is starting and has yet to supply an accepted observation. The first-observation status window is 30 seconds. |
| `live` | The live source supplied an accepted observation and the latest source timestamp is under 120 seconds old. |
| `stale` | The live source has supplied data and the latest source timestamp is at least 120 seconds old. Existing candles remain visible with their timestamps. |
| `unavailable` | Upstream is disabled, reports an outage, ends, or supplies no accepted observation during the startup window. The downstream socket can stay connected. |
| `recorded` | The injected recorded or constructed source supplied an accepted observation. The display explicitly labels the data mode. |
| Browser disconnected | The browser lost its FastAPI socket. The UI shows the upstream status as unknown until a socket supplies a new message. The chart keeps its last data and attempts two reconnects. |

The timeframe selector aborts the previous HTTP request, closes the previous socket, and ignores callbacks belonging to either. A new socket subscribes after the selected HTTP request completes or fails. Each message is checked against the active symbol and interval.

### Integrated live check

After separate approval, start one live-mode backend during an active regular session. Record the UTC attempt window and selected interval. Trace an observation whose source time falls within that session. Capture the normalized AAPL source time and price, the SQLite observation ID and receipt time, the WebSocket candle and metadata, and the matching values displayed in the chart. Match the ID in the socket message to its SQLite row and compare the displayed candle against the backend result for the same timestamp and interval. Check upstream loss with the page still connected and record what the two status fields show. Stop the live backend and verify its connection is closed. If the attempt receives no qualifying update, record the outcome and leave live receipt pending.

Supplemental Prompt 08a used one normal-PowerShell live backend and one Yahoo/AAPL subscription after a restricted-shell preflight stopped at local TCP access. The recorder stored 226 unique observations. The live chart matched persisted observation 193 and its forming 16:37 UTC candle. The unavailable-feed check used a separate constructed recorded fixture. The three-row synthetic CSV remains the practice input for default history. See the [checkpoint record](verification.md#supplemental-prompt-08a---bounded-live-evidence) and [live screenshot](evidence/08a-live-aapl-receipt.png).

## Prompt 09 recorded session replay

The default backend can discover and replay its saved observation database. Replay is disabled when the backend has an upstream provider configured. SQLite opens with `mode=ro` and `PRAGMA query_only = ON`. Replay never creates a missing database, initializes its schema, or calls the observation recorder. Replay accepts the recorder's rollback-journal format. It rejects WAL-mode files before SQLite opens them to avoid creating sidecars. A short read transaction captures the selected rows and their pre-selection context consistently. The connection closes before playback, and reset reuses that in-memory selection.

The selection combines one stored symbol and source with an inclusive UTC receipt start and exclusive receipt end. The backend advances the immutable observation IDs in ascending order. It keeps the original source and receipt timestamps even if the receipt clock went backward. The replay evaluation clock follows the greatest selected receipt time reached so far. Context can supply the opening state and cumulative baseline. It includes current versions before the first selected ID and same-source rows between selected IDs when the receipt clock went backward. The chart starts empty and shows only exchange buckets touched by selected arrivals, including earlier bars affected by late arrivals and the old bucket of a moved correction.

Each arrival replaces a prior version only through its stored `revision_of` link. Same-time observations with no link are independent. The shared one-minute candle code places current rows by source time, then immutable ID. The shared exchange aggregation applies the project's regular U.S. equity calendar. Replay never reveals the final revision before its ID arrives. At completion the selection end becomes the evaluation time for candle-completion metadata. The Vue chart uses one minute during replay and explains why its timeframe control is disabled. Playback and candle completion are separate states.

The captured Yahoo session was replayed through the default app after the live backend stopped. The one-microsecond receipt window selected observation 193. Playback completed at `4×` with the 16:37 UTC candle still forming, full coverage, close `358.1301`, and volume `Unavailable`. The browser used the local replay WebSocket, Yahoo request and subscription counts were zero, and the database hash and count matched before and after. See the [offline replay trace](verification.md#offline-replay-of-the-yahoo-capture) and [replay screenshot](evidence/08a-offline-yahoo-replay.png).

### Replay API and WebSocket

`GET /api/replay/coverage` lists up to 64 recorded `(source, symbol)` choices, their UTC receipt bounds, and counts. The exclusive upper bound is the latest receipt plus one microsecond. The `available` flag indicates whether replay is enabled for this backend. An absent or empty database yields an empty list.

`/api/replay/stream` validates `source`, `symbol`, `start`, `end`, `interval`, and `speed` before playback. It accepts up to 24 hours, 1,000 selected observations, and 4,000 additional context rows. A short range in a long recording can exceed the context limit and will be rejected. The backend supports the same five intervals as the market socket. An empty selection produces state `empty` and leaves the database untouched.

Replay messages use version 1 candle snapshots and metadata with `data_mode: "replay"` and `feed_status: "off"`. Context includes the selection, position, speed, original observation ID and times, original integer source timestamp and unit, verified event and revision IDs, and stored volume fields. `volume_unit` is set only for a verified mapping. The constructed fixture declares cumulative `day_volume` in shares. Yahoo volume remains unknown.

| Message type | Purpose |
| --- | --- |
| `replay_status` | Reports readiness, playing, pause, or an empty selection. |
| `snapshot` | Reports the selected interval's chart after an arrival, a reset, or completion. Candle objects have the existing six fields. Coverage and completion remain in metadata. |
| `error` | Reports `failed` with a bounded public message. |

Send `{"action":"play","speed":4}` to start or resume at `1×`, `2×`, or `4×`. The server caps each recorded inter-arrival gap at two seconds before dividing it by speed. Pause keeps the remaining delay. Reset returns to `ready` and clears the chart. Speed changes wall-clock pacing only. The server allows four replay sockets per process, with a 45-minute limit and at most 4,096 small commands per socket. A delayed message from a closed socket or a retired coverage request cannot update the current chart.

## Part 4.2 planned extension

The foundation plan starts at published Part 4.1 commit `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f` on `feature/assignment-4-part-2`. See the [implementation plan](part-4-2-implementation-plan.md) for approved schema/API designs, defaults, exact fixtures, and final scope refinements. This table records the foundation design; the Prompt 09F-09H sections below describe subsequent assigned implementation. The protected original recording remains version 1, independent of disposable version-2 feature fixtures.

| Planned path | Reuse and state boundary |
| --- | --- |
| Existing observations and replay prefixes to candles | Keep immutable source/receipt identity, revision order, exchange aggregation, and source-volume evidence. |
| Completed candles to indicators | Python computes SMA and crossover state, followed by rolling range through a common interface. Warm-up gaps and coverage remain explicit; Part 4.2 omits provisional forming-candle previews. |
| Manual action to simulated execution | Use one reusable Python execution/accounting function with stable request IDs, one pending manual order, acceptance-time close quantity, next eligible observation fills, and atomic SQLite updates. |
| Historical snapshot to backtest | A sequential cursor exposes each completed bar's open/fill and close/decision phases. The same confirmed indicators and accounting rules operate against a separate backtest ledger. |
| SQLite to FastAPI to Vue | Return saved indicator settings, simulated account/order/fill/P&L state, and bounded backtest evidence through HTTP after commits. Keep existing market/replay WebSockets unchanged, defer notification sockets, retire stale HTTP/socket contexts and provide readable equivalents for chart information. |

Pure Part 4.1 replay continues opening the protected original version-1 recording read-only. Normal development never migrates or modifies that file. Migration implementation/checks use verified byte-for-byte disposable copies. Before any separately authorized runtime migration, verify an ignored archival copy and migrate a separate explicit v2 target, keeping copied observations/FKs in that target. Record original, archival, and migrated hashes separately and preserve both recorder/replay compatibility. The 120-second freshness rule applies only to live/constructed manual execution evidence; replay uses its logical receipt-order clock. Part 4.2 omits forming-candle previews. The foundation design requires future account resets and backtest reruns to retain the original recording and earlier history; Prompt 09H adds neither operation. The foundation checkpoint produced the design and governance records for later reviewed implementation.

## Part 4.3 compatibility informed by Activities 3–5

The [compatibility plan](part-4-2-implementation-plan.md#part-43-compatibility-informed-by-activities-35) draws only architectural guidance from the three fully reviewed professor PDFs. Deterministic Part 4.2 indicators/actions/backtests have no model probabilities. A future Decision API returns an assessment; only the existing application account/action service may validate and apply a simulated action. Future Vue/handler/tool callers must reuse that service and existing calculations, with no duplicate accounting or execution.

Prompt 09H implements the planned paper_positions.position_version: it starts at zero and advances once per committed fill, while account state_version sequences broader events. Every buy/sell/close includes expected_position_version and immutable symbol/interval/source/mode, cutoff/watermark, fingerprint/configuration, account/context, and position evidence. Store its accepted version basis, resolve existing request IDs before stale-version checks, and retain all current pending/close-quantity/transaction protections. After an ambiguous response, retrieve the recorded outcome by the original request ID before retrying. Mismatched/delayed context or version cannot update the current account/interface.

Future validated LONG may request buy only when flat and EXIT close only when long; HOLD/WAIT make no order. SHORT stays unsupported and is never translated into sell/close. These mappings remain application-controlled and require the current version. Offline planned tests cover stale versions, ambiguous/conflicting retries, mismatched snapshots, no-op/unsupported choices, and thin-wrapper service parity. Preserve unavailable/partial/stale evidence. SDK/key additions, Decision API, chat, scanners, monitors, automated agent trading, and other Part 4.3 implementation remain deferred. The existing WebSockets, migration/capture protections, and Part 4.1 report boundary stay unchanged.

## Prompt 09F confirmed SMA and crossover

The first implemented Part 4.2 feature adds [exact SMA calculation](../backend/app/indicators.py), a [read-only router](../backend/app/indicator_routes.py), and Vue rendering/request validation. Existing candles, metadata, exchange alignment, revision policy, source-volume evidence, and the market/replay WebSocket protocols are reused. The 09F checkpoint introduced no account, order, schema migration, provider session, saved configuration, or model/agent feature.

Python validates matching ordered unique UTC-minute candles and metadata, finite decimal prices, completion/coverage, and strict integer windows 1–500 with short less than long (defaults 5/20). Only completed closes enter exact Fraction prefix sums. There is no value before a full window. Initial equality leaves side unset; the first non-equal comparable pair establishes a side; subsequent equality retains it. Only a real below/above change emits a confirmed crossover. Forming rows retain prior side but have null SMA/exact values and no marker; they do not advance the completed count. Completed partial coverage remains visible and eligible. Missing timestamps remain missing.

### Read-only indicator request

At the 09F checkpoint, `GET /api/indicators/values` added one HTTP operation, bringing that checkpoint's total from three to four. Both existing WebSocket routes and version-1 messages are unchanged.

| Query | Contract |
| --- | --- |
| Common | `symbol=AAPL`, one of `1m,5m,15m,1h,1d`, `short_window`, `long_window`, exact `as_of`, and local `generation`. Market mode defaults when `mode` is omitted. |
| Market | `mode=market` uses the same application history function as `/api/history`, with the chart's evaluation time and ordinary calendar/current-time validation. No raw candle arrays are accepted. |
| Replay | `mode=replay`, original `source`, UTC `start/end`, `position`, and matching `observation_id` when position is nonzero. Position zero omits observation ID. Reconstruct only that receipt-ID prefix with ReplayArchive/ReplayCursor. Validate exact frame as_of, including separate final-arrival/completed-frame times; use replay's logical clock, not current wall time. |
| Bounds/errors | Reject unknown/duplicate parameters, unsupported symbol/interval, invalid/bool/fractional/oversized windows, malformed UTC, and mismatched prefix identity with safe 422. Query size is at most 2,048 bytes, generation at most 2,147,483,647, and existing replay 24-hour/1,000-event/4,000-context budgets remain. Storage/read failure uses safe public 500/503 without exception or path text. |

Responses include source/data mode, symbol/interval, exact evaluation time, generation, replay context or null, windows, completed count, and timestamped rows. Each row includes completion/coverage counts, short/long display values or null, exact numerator/denominator strings or null, retained side, crossover, windows, and a receipt-prefix input fingerprint. The top-level candle fingerprint hashes canonical UTC-minute inputs, normalized plain decimal strings, volume null/known evidence, and matching metadata. The input hash includes windows; a separate context hash includes source/mode/evaluation/replay/generation. Prefix fingerprints do not include future rows, so batch and incremental evidence agree.

`ReplayCursor.advance_to()` factors the existing receipt/revision state transition and renders a requested prefix once. The original `advance()` still renders each emitted replay step. This avoids repeatedly calculating discarded intermediate charts and preserves the existing WebSocket pacing/messages, original observations, and read-only/query_only connection. The original recording is never copied over or migrated.

Vue hashes the active chart inputs independently for identity checking, without calculating averages or crossovers. It aborts/retires obsolete requests for settings, mode, timeframe, selection/reset/generation, prefix/as_of changes, and unmount. A late response cannot replace the current lines/table unless every context/hash matches, including microsecond evaluation identity. Purple/orange lines and arrows are accompanied by a legend, current confirmed status, required/available warm-up counts, field messages, and a keyboard-readable timestamp/completion/coverage/value/side/crossover table. Live announcements are limited to meaningful user actions, errors, and new crossover identities.

The required constructed seven-row 2/3 fixture and an extreme forming eighth candle are covered separately from saved Yahoo evidence. See the [checkpoint results](verification.md#prompt-09f---deterministic-sma-and-crossover). Final normal-PowerShell verification passed all seven browser tests in 46.0 seconds, including both SMA flows and the existing regressions, with no remaining listeners on ports 8000/5173. The production-only audit reported zero vulnerabilities. The preliminary managed-shell EACCES restriction and 6/7 response-ownership failure remain documented as history; all assertions and cleanup remain intact.

## Prompt 09G configurable indicators and disposable schema v2

The [assigned checkpoint](../prompts/09g-part-4-2-configurable-indicators.md) implements the approved common registry and configuration table. `indicator_registry.py` validates one `{window}` setting for `sma` and `rolling_range`, from 1 through 500, rejecting booleans, fractions, extras, and non-finite values. Its SMA adapters delegate to the unchanged verified calculator, preserving the 5/20 pair, equality, crossover, and seven-row behavior. Rolling range uses exact completed highs/lows. Both return timestamped display/exact values or null, price units, required/available counts, completion/coverage, type/settings/calculation versions, and canonical candle/input/context fingerprints. Partial completed bars count; no missing or forming input is invented.

The 09G checkpoint had eight public HTTP operations and two unchanged WebSocket routes. Its four new type/configuration operations and extended values operation are summarized here; 09H brings the current HTTP total to fifteen:

| Operation | Contract |
| --- | --- |
| `GET /api/indicators/types` | Registry metadata and a configuration-storage availability flag; does not initialize storage. |
| `GET /api/indicators/configurations` | Current versions for explicit `chart_key`, `source`, `data_mode`, `symbol`, `interval`, with echoed request generation. |
| `POST /api/indicators/configurations` | The same scope plus stable `request_id`, name, type, `{window}` settings, and enabled state. Identical retries return the original immutable result. |
| `PUT /api/indicators/configurations/{configuration_id}` | Immutable row ID, same scope, stable request ID, expected version, and new name/settings/enabled state. Appends a version; only the old `is_current` projection changes. |
| `GET /api/indicators/values` | Preserves the 09F pair contract. Named values additionally bind configuration ID/version, chart key, source/mode, and the existing evaluation/replay-prefix context. Historical versions remain auditable. |

The chart key is a stable digest of source/mode/symbol/interval under the primary chart identity, independent of replay position. A key cannot be rebound to another context. Names are trimmed printable 1-64 characters; request/context identities are bounded safe strings. Request bodies are at most 4,096 bytes and reject duplicate/extra fields; queries are at most 2,048 bytes. A chart context has at most 100 current instances, including disabled instances, and list overflow fails explicitly rather than silently truncating. Responses use bounded fixed errors: 422 malformed input, 404 unknown IDs, 409 idempotency/name/context/version/limit conflict, and 503 unavailable configuration storage. Public mutation results omit mutable `is_current`, so an accepted request retry still returns its exact original immutable result after later edits. Current-list refresh is separate from historical outcomes.

`migrations.py` implements the plan's 13 new STRICT tables and 14 explicit indexes, with all planned decimal/rational/UTC/hash families and foreign keys. It preserves the observations table, original indexes/rows/revisions/fingerprints, and sequence. Every production connection enables foreign keys. Explicit migration validates the complete v1 signature and rollback-journal mode before opening a write transaction; all DDL and the final version update share `BEGIN IMMEDIATE`/COMMIT. Any injected failure rolls back schema/version. A valid v2 migration call returns a byte-preserving no-op; malformed/unsupported versions fail before mutation. The complete canonical v2 schema signature is checked, including constraints/indexes, rather than just table presence.

Migration/configuration guards refuse the original recording, resolved/same-file/hard-link aliases, reserved archive locations, and explicitly protected archive paths. Browsers never supply filesystem paths. ObservationStore and read-only/query_only ReplayArchive accept validated v1/v2 observation contracts. Ordinary startup never auto-migrates: `configuration_database_path` defaults to absent, and explicit missing/v1/invalid storage leaves health working while configuration routes report unavailability. Only generated disposable databases are migrated/written in this checkpoint. Runtime migration remains separately reserved; the original protected v1 hash is never equated with a migrated v2 file hash.

Vue lazily discovers types when the accessible saved-indicators panel opens, preserving the existing seven browser flows without extra startup requests. It provides named save/edit/enable controls, matching colored series, units/warm-up metadata, and numeric tables. Configuration lists, writes, values, and draft acknowledgements have separate retirement checks. Context/version/input fingerprints prevent delayed settings, chart/timeframe/mode/replay/reset/unmount responses from replacing active evidence. No calculation occurs in Vue and no indicator/account fields are added to market/replay WebSockets. The [final verification](verification.md#final-prompt-09g-normal-powershell-acceptance) records nine tests passed in 1.0 minute in normal PowerShell, including saved configurations and all earlier regressions, with zero external application/provider requests and no remaining service listeners. Constructed indicator evidence remains distinct from earlier Yahoo receipt/replay. The prior zero-vulnerability audit is retained with unchanged locks; a fresh managed audit was blocked by registry DNS and is not claimed as passing.

## Prompt 09H atomic simulated order execution

The [assigned checkpoint](../prompts/09h-part-4-2-simulated-execution.md) adds [pure exact accounting](../backend/app/paper_math.py), one [transactional account/action service](../backend/app/paper_accounts.py), [server-owned stream coordination](../backend/app/paper_streams.py), and [seven HTTP account operations](../backend/app/paper_routes.py). The accessible account panel opens lazily. Accounts, orders, fills, balances, and realized P&L are explicitly simulated; constructed execution stays distinct from live or replay evidence. No broker, provider request, or external network call is part of this execution path.

`create_app(paper_database_path=...)` opts in to an existing, separately configured v2 database. The default is `None`. Full canonical v2 schema validation, rollback-journal checks, protected-path guards, and foreign keys apply; startup never creates or migrates paper storage. Missing, v1, malformed, or disabled paper storage leaves ordinary health/history working and makes all seven account operations return safe 503 `storage_unavailable`. Observation persistence and paper execution must resolve to the same database for a trusted execution context, so each fill's observation foreign key refers to that copied recording. Prompt 09H changes no table, index, migration, schema version, or market/replay message version. Pure replay of the original v1 recording remains read-only and independent of paper writes.

The application currently has **15 public HTTP operations and two unchanged version-1 WebSocket routes**. The seven additions are:

| Operation | Contract |
| --- | --- |
| `POST /api/paper/accounts` | Stable request ID, name, optional initial USD cash (default `1000`), source/mode/symbol, and replay range when applicable. The server creates the account context and captures the active stream boundary. |
| `GET /api/paper/accounts` | Bounded account page plus server-owned active execution context and echoed UI generation. Optional `creation_request_id` finds an ambiguous creation directly. |
| `GET /api/paper/accounts/{account_id}` | Current cash, quantity, exact average cost and realized P&L, pending order, state/position versions, and nullable `action_basis`. Saved state/history remain readable after execution authority retires. |
| `POST /api/paper/accounts/{account_id}/actions` | `buy`, `sell`, `close`, `hold`, or `wait`. Buy/sell carry integer quantity; close fixes the whole position quantity at acceptance. Hold/wait create no order and change no persisted account state. |
| `GET /api/paper/accounts/{account_id}/orders/by-request/{request_id}` | Original order identity and its fill, if resolved; no current account projection. |
| `GET /api/paper/accounts/{account_id}/orders` | Immutable acceptance evidence and current order status, paginated by opaque cursor. |
| `GET /api/paper/accounts/{account_id}/fills` | Persisted fill evidence, exact accounting results, and linked observation identity, paginated by opaque cursor. |

For a new buy/sell/close, Vue echoes the server's `action_basis`, including account/context, expected position version, symbol/interval/source/mode, evaluation time, execution epoch, revealed observation/source-time watermarks, and canonical evidence/hash. Candle evidence comes from the existing backend history or owned replay cursor; unrelated configuration/dataset fields remain explicitly null. Browser-supplied row IDs cannot select an execution price or watermark. HTTP view queries accept mode/interval/generation, not arbitrary execution prefixes. The service rechecks the echoed basis against a fresh locked capture. Live/constructed evaluation can move forward without a changed prefix or evidence; replay must match its exact logical evaluation time.

Market acceptance and event processing always acquire the feed lock before the paper coordinator lock. Replay uses the coordinator lock around cursor transitions and paper processing. A newly accepted observation commits first; the paper observer processes that exact stored row and commits any fill before ordinary candle publication. The execution watermark/price tracks only eligible events, separately from the feed's latest source timestamp. Startup recovery reads only IDs at or below the restored feed-owned boundary, never a database-wide maximum. A failed observer retires usable paper authority rather than skipping the failed price and filling at a later one; an owned market restart reprocesses committed arrivals in ID order and the service skips already processed IDs.

An order fills once at the next eligible observation ID strictly after its accepted boundary, at that row's positive price with zero fees. Exact repeats add no event; verified corrections, backward source times, and ineligible rows advance only the processed cursor. Live/constructed usability requires source-to-receipt delay from zero through 120 seconds, excluding future-source and stale receipts. Replay uses selected arrival IDs and its logical receipt clock without applying current wall time or live freshness. Preselection/nonselected chart context informs candle reconstruction but is explicitly ineligible for execution; at replay position zero, execution price/watermarks are null. Existing candle completion, coverage, revision, and volume rules are unchanged.

Only the explicit paper-enabled app issues an opaque HttpOnly, SameSite=Strict correlation cookie on existing API responses, including replay coverage. It correlates that browser's replay socket with HTTP account requests; it is not authentication. Cookie values stay internal and are excluded from public basis, database evidence, logs, screenshots, and shared records. Public execution epochs are separately generated. A missing cookie cannot attach replay authority. Reset/disconnect retires that epoch and its account attachments while preserving ledger/order evidence; a new replay session cannot reactivate an old pending order. Constructed market restart can resume the same persisted source context. No new WebSocket query, field, command, notification socket, or HTTP session-creation operation is introduced.

SQLite `BEGIN IMMEDIATE` serializes creation, acceptance, and fill transitions. Stable creation/action IDs are resolved and their canonical payload hashes compared before context freshness, position, pending-order, or capacity checks. Identical retries return the same account/order identity and persisted outcome; changed payloads conflict. An action response may include a current account projection, so Vue refreshes current state separately from historical lookup evidence. An ambiguous response retains its original payload/ID and performs lookup before any explicit same-ID retry. A stale position response requires refreshed state and deliberate review. The existing unique pending-order constraint allows one pending manual order per account. A fill atomically records the fill and one fill-only P&L snapshot, updates position/cash/cost/realized P&L and order status, and advances versions; any failure rolls back the whole transition. Business rejections such as insufficient cash or oversell produce a saved rejected order without a fill. `position_version` starts at zero and advances only on fills; `state_version` also advances on accepted/rejected orders and resolution. Cursor-only progress and hold/wait do not advance either version.

Accounting uses exact `Fraction` values derived from finite decimal facts. Existing observation REAL prices use their stored decimal spelling, not binary expansions. Cash/prices use canonical terminating decimal text; weighted cost and realized P&L use reduced numerator/positive-denominator integer text, preserving repeating fractions across partial sales. Flat positions have null average cost. Two-decimal half-even strings are display-only and never feed accounting. Initial cash accepts a string/integer (JSON floats are rejected), must be positive and at most USD 1 billion; quantities and positions are bounded at one million. Canonical decimals have at most 128 characters and rational integers at most 1,024 digits; an unrepresentable transition fails atomically with `numeric_limit`. Numeric observation/account/order/fill IDs and state/position versions stay within signed 64-bit bounds; request/context identities are bounded strings.

Names and request identities are bounded at 64 characters; account bodies at 16,384 bytes, queries at 1,024 bytes, pages at 1-100 rows, and UI generation at 2,147,483,647. The service atomically caps persisted accounts at 1,000 per source/mode after resolving creation retries. The coordinator bounds matching accounts at 1,000, correlated replay sessions at 16, and attachments at 16,000; the existing replay transport still allows only four sockets. Errors are bounded: 422 invalid input, 404 opaque unknown account/request, 409 request/context/version/pending/numeric/account-limit conflict, and 503 unavailable storage. This checkpoint adds neither account reset, backtesting, full valuation/P&L history, short selling, automated decisions, nor model/agent features.

Final supplied normal-PowerShell evidence reports **10 Playwright tests passed in 2.0 minutes** under a **180-second complete-suite global bound**. The first normal-PowerShell attempt reached 8 passed and 2 not run at the earlier 120-second global limit, without a test assertion failure and with both ports released; the successful second and final bounded run supersedes it. Individual limits remain 45 seconds by default and 75 seconds for the two-run replay test. No application/test behavior or dependency changed during this documentation finalization, and the browser suite was not rerun here. The current command is:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=180000
```

Independent SQLite and Vue evidence agree on buy 4 at 100 → cash 600, 4 shares, average 100, realized 0; sell 1 at 110 → cash 710, 3 shares, average 100, realized 10; close the acceptance-time quantity 3 at 105 → cash 1025, zero shares, unavailable average, realized 25. Four orders (three filled and one safely rejected sell), three fills, and three fill snapshots remained. Position version ended at 3 and fill state versions were 2, 4, and 6. Backend restart preserved the complete ledger; identical retries and historical lookup returned original outcomes without duplicates. Hold/wait and rejection did not change balances or holdings. All existing market, indicator, saved-range, stale-response/socket, and replay regressions passed. Application errors, external browser/provider requests, and Python external attempts were zero; ports 8000/5173 had no final listeners. Intentional-outage and teardown ECONNREFUSED/ECONNRESET messages were non-failing.

The [verification record](verification.md#prompt-09h---atomic-simulated-order-execution) retains the earlier managed startup/cleanup failures separately from final acceptance. Dependencies/locks are unchanged. The prior zero-vulnerability production audit remains valid historical evidence; the fresh managed-shell audit failed registry DNS and is not reported as a fresh pass.
