# Prompt 09K — Bounded Yahoo Historical Snapshot and Reproducible Backtest Evidence

Continue Assignment 4, Part 2 in:

The live-market-workstation repository root

Read this prompt completely before changing anything. Read AGENTS.md, README.md, docs/part-4-2-implementation-plan.md, docs/design-pipeline.md, docs/verification.md, handoffs/current.md, and Prompt 09J.

This checkpoint implements the approved bounded historical-Yahoo demonstration. Do not begin CI, final report preparation, video recording, merging, or Canvas submission.

## 1. Mandatory preflight

Before editing:

- Confirm the active branch is `feature/assignment-4-part-2`.
- Require local, tracking, and actual remote feature to equal:
  `cc08a015290440e8a9139992b09abddcd85583bf`
- Require local, tracking, and actual remote `main` to equal:
  `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`
- Confirm the worktree and index are clean.
- Confirm origin is:
  `https://github.com/srinidhid2004-design/live-market-workstation.git`
- Confirm ports 8000 and 5173 have no unrelated listeners.
- Verify the protected Part 4.1 recording read-only:
  - schema version 1
  - 226 observations
  - integrity `ok`
  - zero foreign-key violations
  - zero sidecars
  - SHA-256:
    `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`
- Confirm the existing 26 HTTP operations and two WebSocket routes before editing.
- Confirm all dependency declarations and locks are unchanged and installed.
- Do not modify dependencies.
- Save a public-safe copy of this prompt as:
  `prompts/09k-part-4-2-historical-yahoo-backtest.md`
- Replace only the private absolute project path in the public prompt record with a repository-root reference. Preserve the rest of this prompt.

If the branch, refs, origin, Git state, protected database, dependency state, or ports do not match, stop and report the mismatch.

Do not stage, commit, push, merge, or migrate the protected runtime database.

## 2. One explicitly authorized provider attempt

This checkpoint authorizes exactly one bounded top-level Yahoo Finance historical retrieval attempt through the already installed `yfinance` dependency.

Retrieve:

- symbol: `AAPL`
- interval: `1d`
- requested start: `2025-01-01`
- requested end: `2026-01-01`, exclusive
- adjustment: unadjusted
- corporate actions: request and preserve metadata when the installed API supports it
- maximum top-level retrieval timeout: 30 seconds
- retries by our application/checkpoint code: zero

The single top-level yfinance operation may perform its normal internal cookie, crumb, DNS, redirect, or data requests. Instrument and report the observable provider/network activity when practical, but do not make a second top-level retrieval call.

Do not open the Yahoo streaming WebSocket. Do not contact a broker, model provider, OpenAI API, or any other market-data provider.

If the retrieval fails, times out, returns invalid data, or is empty:

- make no retry;
- do not substitute another provider or fabricated “historical Yahoo” data;
- record the exact bounded failure honestly;
- leave the deterministic constructed backtest working;
- complete offline implementation and tests where possible;
- stop at the review checkpoint with live historical receipt unverified.

## 3. Historical retrieval adapter

Add a narrowly scoped Python adapter around the existing yfinance installation.

It must:

- accept only AAPL for this checkpoint;
- accept only the approved daily range and interval for the live evidence path;
- request unadjusted OHLC data explicitly;
- use bounded input sizes and timeout;
- never accept a filesystem path from an HTTP/browser request;
- normalize provider timestamps to canonical UTC;
- preserve the source timezone and record it separately;
- preserve requested and actual ranges separately;
- record the installed yfinance version;
- record retrieval UTC and import UTC separately;
- record the request parameters and adjustment policy;
- record whether actions, splits, or dividends were returned;
- record the volume interpretation;
- record missing-session and gap policy;
- record exchange calendar name/alias;
- record that the result is a static vendor snapshot that may contain later vendor corrections;
- reject duplicate or unordered timestamps;
- reject non-finite or nonpositive OHLC prices;
- enforce OHLC bounds;
- reject negative volume;
- preserve unavailable volume as null;
- validate the data against the applicable regular U.S. equity schedule, including holidays, early closes, and daylight-saving changes;
- never synthesize a missing bar;
- calculate canonical candle, content, and provenance hashes before persistence.

Tests must inject a fake provider result. Routine automated tests must make zero external requests.

## 4. Separate ignored historical-evidence database

Do not modify or migrate `backend/data/observations.sqlite3`.

Create or reuse only a separate, explicit, ignored historical-evidence SQLite target. It must not become the default application database.

If schema v2 is required:

- initialize or copy only a disposable non-protected database;
- explicitly migrate that separate target;
- verify its pre/post integrity and schema;
- never copy over or alias the protected recording;
- never change ordinary application startup behavior.

Import the successful Yahoo result through the existing immutable historical-dataset service as:

- `origin_type = historical_yahoo`
- `source_name = yahoo_finance`
- `symbol = AAPL`
- `interval = 1d`
- `requested_interval = 1d`
- `adjustment = unadjusted`
- normalized timezone UTC
- all accepted daily rows complete
- one immutable dataset content identity
- one immutable provenance identity

Persist the approved metadata, requested/actual dates, first/last candle UTC, count, retrieval/import times, calendar policy, gap policy, adjustment policy, volume interpretation, library version, and corporate-action limitations.

Do not commit the raw Yahoo dataset or ignored evidence database. The public repository may contain sanitized metadata, hashes, results, documentation, tests, and screenshots, but not the ignored runtime SQLite file or provider cache.

A repeated import of the exact same snapshot must resolve idempotently. A conflicting snapshot or changed provenance under the same stable request identity must fail safely without mutation.

## 5. Run the historical backtest

Run the existing Prompt 09J sequential backtest service against the imported Yahoo snapshot using:

- short SMA: 5
- long SMA: 20
- initial cash: 10000 USD
- entry quantity: 10 whole shares
- fees: 0
- slippage: 0
- long-only
- no borrowing
- no shorting
- no forced final liquidation

Do not calculate results in Vue.

The existing event order must remain:

1. Fill a previously pending eligible order at the current candle open.
2. Mark account equity at the current candle close.
3. Advance confirmed SMA values using only the completed prefix.
4. Submit any new signal-derived order for a later candle.

Record the actual result without requiring it to be profitable.

Report:

- dataset count and actual first/last session;
- exact dataset content/provenance hashes;
- completed/warm-up/hold/wait decisions;
- crossover count;
- orders and fills;
- unfilled final order, if any;
- final cash;
- final shares and average cost;
- realized and unrealized P&L;
- total P&L;
- final equity;
- absolute and percentage return;
- maximum drawdown;
- whether a final open position remains.

Returns exclude dividends, fees, slippage, spread, latency, liquidity limits, taxes, and market impact. Unadjusted prices must remain clearly labeled. Do not imply future profitability or investment advice.

## 6. Independent verification

Build a genuinely independent reference that does not call the production backtest engine.

Using separate Fraction/Decimal and SQLite or an independently written prefix processor:

- recompute SMA 5/20 from only each available completed prefix;
- identify every crossover;
- verify every pending order is filled only at a later candle open;
- verify the ordered decisions, orders, fills, close-equity points, and terminal summary;
- verify maximum drawdown from the equity series, including initial equity;
- compare batch and one-candle-at-a-time processing;
- prove that changing or appending only future rows cannot change earlier evidence;
- verify the final unfilled/open-position behavior;
- verify an identical retry returns the same dataset/run without duplicate rows;
- verify restart preserves the immutable dataset and complete run;
- verify the historical run changes no manual account, paper order, fill, or P&L row.

Do not derive the independent expected result by importing production backtest calculation functions.

## 7. Vue historical evidence

Extend the existing `Historical backtest — simulated` interface without creating a second calculator.

Clearly display:

- `Yahoo Finance historical snapshot`
- `Static snapshot — not live`
- AAPL
- daily interval
- requested and actual UTC/date range
- candle count
- source timezone and normalized timezone
- unadjusted-price policy
- retrieval time
- dataset content fingerprint
- provenance fingerprint
- yfinance version
- corporate-action warning
- missing-bar policy
- SMA 5/20
- $10,000 starting cash
- 10-share entry size
- zero fees/slippage
- decisions, orders, fills, equity, return, and drawdown
- final open position or flat state
- final unfilled order reason, if applicable
- explicit simulated/non-advice/future-results warning

The chart and accessible table must show equivalent equity/drawdown evidence. Do not rely only on color.

The historical snapshot must never appear as live, recorded WebSocket, replay, constructed, or synthetic CSV data.

Retire stale dataset, run, pagination, or history responses after selection/settings/context changes. A delayed historical response must not replace the selected constructed run, and a delayed constructed response must not replace the Yahoo run.

## 8. Automated tests

Add offline tests for:

- provider-adapter validation with injected data;
- requested versus actual range;
- source timezone and UTC normalization;
- unadjusted metadata;
- corporate-action metadata;
- holidays, early closes, and daylight-saving normalization;
- duplicate, unordered, missing, invalid OHLC, non-finite, and invalid-volume rows;
- gaps retained without synthetic bars;
- null versus zero volume;
- canonical content/provenance hashes;
- dataset import idempotency/conflict;
- historical dataset immutability;
- no writes to the protected recording;
- exact historical run versus the independent reference fixture;
- batch versus stepwise equality;
- no-look-ahead invariants;
- restart persistence;
- manual-account isolation;
- zero provider calls in routine tests;
- historical/constructed UI distinction;
- stale-response retirement;
- all prior 13 Playwright regressions.

Mocked tests must not depend on current Yahoo values. Only the one separately authorized real retrieval may use the network.

## 9. Browser and evidence verification

Run:

- complete backend unittest discovery;
- focused historical/backtest tests;
- all frontend Node checks;
- Python and JavaScript syntax checks;
- `pip check`;
- ESLint with zero warnings;
- production build;
- complete Playwright suite with the current 300-second global bound;
- `git diff --check`;
- documentation/link/safety/preservation checks;
- final port/process cleanup.

Preserve every existing individual test limit. If the complete suite genuinely needs more than 300 seconds, use the smallest justified bounded increase and document the preliminary and final runs separately.

Do not claim browser success unless the complete suite passes.

Create and visually inspect:

`docs/evidence/09k-historical-yahoo-backtest.png`

The screenshot must show the actual imported Yahoo historical snapshot and its real run, including:

- historical snapshot labeling;
- AAPL and daily interval;
- actual date range and candle count;
- unadjusted policy;
- retrieval/provenance evidence;
- SMA 5/20 settings;
- final equity and return;
- maximum drawdown;
- orders/fills;
- open-position or final-order state;
- simulated/non-advice warning.

Ensure the screenshot has no private path, credential, cookie, provider payload, or sensitive metadata.

## 10. Documentation

Update only relevant files:

- README.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md
- source/tests/UI required for this checkpoint
- the Prompt 09K record
- the new sanitized screenshot

Clearly distinguish:

- the deterministic constructed Prompt 09J fixture;
- the one-time historical Yahoo snapshot;
- Part 4.1 recorded/replay evidence;
- Part 4.1 live-stream evidence;
- synthetic CSV practice data.

Document what the historical run establishes:

- the application can import a bounded real provider snapshot;
- provenance and immutable snapshot identity are preserved;
- the same deterministic strategy/accounting service runs on that snapshot;
- results are reproducible from the saved local snapshot;
- no-look-ahead ordering remains intact.

Document what it does not establish:

- future profitability;
- point-in-time knowledge of later vendor corrections;
- total return including dividends;
- real execution quality;
- liquidity, spread, fees, slippage, latency, taxes, or market impact;
- results on other symbols, intervals, ranges, or market regimes.

Do not begin GitHub Actions/CI, runtime migration of the protected recording, Decision API, agents, chat, voice, final report/video, merge, or Canvas submission.

## Review checkpoint

Stop after implementation and verification.

Do not stage, commit, push, merge, or migrate the protected runtime database.

Report:

- whether the single authorized Yahoo attempt succeeded;
- top-level attempt count and observable provider request count;
- exact request parameters and timeout;
- actual candle count/range;
- content/provenance hashes;
- adjustment/timezone/calendar/gap/action policies;
- exact historical backtest settings;
- actual decisions/orders/fills/equity/return/drawdown/open-position result;
- independent reference comparison;
- restart and idempotency evidence;
- backend/frontend/browser totals;
- provider/external-request counts for routine tests;
- protected recording schema/count/integrity/hash;
- final listener cleanup;
- exact changed-file scope;
- full `git status --short`;
- limitations and deferred CI/finalization work;
- suggested commit subject:

`Add bounded Yahoo historical backtest evidence`

If the provider attempt or any required verification is unavailable, state that plainly and stop for review without fabricating success.