# Prompt 09K-B — Finalize successful Yahoo historical evidence

The separately authorized normal-PowerShell evidence run succeeded. Do not contact Yahoo or any other provider again.

Use only the saved ignored evidence at:

frontend/.cache/09ka-historical-evidence/

The successful sanitized summary reported:

- outcome: verified
- retrieval_outcome: accepted
- top-level attempts: 1
- application retries: 0
- observable requests: 4 GETs
- response status counts: three 200 and one 404
- elapsed provider time: 10.958 seconds
- accepted candles: 250
- source: yahoo_finance
- symbol: AAPL
- interval: 1d
- requested range: 2025-01-01 through exclusive 2026-01-01
- actual first candle: 2025-01-02T14:30:00.000000Z
- actual last candle: 2025-12-31T14:30:00.000000Z
- actual final session end: 2025-12-31T21:00:00.000000Z
- adjustment: unadjusted
- source timezone: America/New_York
- normalized timezone: UTC
- expected/observed sessions: 250/250
- missing sessions: 0
- corporate actions: four dividends; no dividend credits or split-adjusted holdings
- yfinance version: 1.8.0
- content hash:
  51d7a6405af9ba21de6577ee095680712e07277e5353a1e8004703e92c17fef4
- provenance hash:
  8ce3218495ab3f9b1ac92c7b5fd1acdb081665a0ee48b3f10dfe2d0c109a6fdc
- dataset rows hash:
  1299ddfae6c70b8999784ce9e85af8f9769f4df5793ab94dbc3c7d96bd851161
- evidence database hash:
  82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c
- database schema: 2
- database integrity: ok
- foreign-key violations/sidecars: 0/0
- decisions/equity points: 250/250
- crossovers: 17
- actions: buy 8, close 8, hold 129, wait 105
- orders/fills: 16/16
- rejected/unfilled orders: 0/0
- initial cash: 10000
- entry quantity: 10
- SMA: 5/20
- final cash/equity:
  9733.0000305175778
- final quantity: 0
- average cost: unavailable
- realized/total P&L:
  -1334999847412111/5000000000000
- unrealized P&L: 0
- displayed realized/total P&L: -267.00
- displayed final cash/equity: 9733.00
- percentage return:
  -1334999847412111/500000000000000
  = -2.669999694824222%
- maximum drawdown:
  6820001220703127/101019000244140624
  = 6.751206%
- final position: flat
- independent reference: exact match
- identical dataset/run retry: true
- restart database hash: unchanged
- manual account ledger: isolated and empty in the evidence database
- protected Part 4.1 recording before/after:
  bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8
- protected recording unchanged: true
- ports free and owned cleanup verified: true

Tasks:

1. Read and validate the saved summary and evidence database read-only.
2. Verify their hashes and exact result values independently.
3. Make zero provider/network requests.
4. Start only the local backend/frontend processes required to display this saved historical run.
5. Use the explicit ignored historical-evidence database; never use or migrate the protected recording.
6. In installed Chrome, display the actual saved Yahoo historical dataset and run.
7. Verify the UI visibly distinguishes:
   - Yahoo Finance historical snapshot
   - Static snapshot — not live
   - Simulated backtest
   - AAPL daily
   - unadjusted
   - actual requested/range/count/provenance
   - four uncredited dividends
   - SMA 5/20
   - $10,000 initial cash
   - 10-share entry quantity
   - 16 orders and 16 fills
   - final equity $9,733.00
   - P&L -$267.00
   - return approximately -2.67%
   - maximum drawdown 6.751206%
   - flat final position
   - no future-profitability or financial-advice claim
8. Confirm the equity table/chart and decision/order/fill histories come from the saved server results, not Vue calculations.
9. Create and visually inspect:
   `docs/evidence/09k-historical-yahoo-backtest.png`
10. Ensure the screenshot contains no private path, cookie, credential, provider payload, or sensitive metadata.
11. Update README.md, docs/design-pipeline.md, docs/verification.md, and handoffs/current.md:
   - preserve the earlier restricted-shell DNS failure as preliminary history;
   - record the later separately authorized successful normal-PowerShell attempt;
   - distinguish the successful Yahoo snapshot from the injected 50-session offline fixture and constructed Prompt 09J dataset;
   - record all real hashes, provider request counts, assumptions, results, limitations, restart evidence, and protected-recording preservation;
   - state that no further provider attempt is authorized or needed.
12. If no source/test behavior changes, do not rerun the complete 15-test suite unnecessarily. Retain its verified 15/15 result and run the focused saved-historical browser flow plus syntax, frontend checks, lint, build, documentation, safety, preservation, diff, and cleanup checks.
13. If any source/test behavior changes, rerun all required backend/frontend/browser checks using the current 300-second global bound.
14. Confirm ports 8000/5173 are released and no owned process remains.
15. Confirm the ignored evidence database remains untracked.
16. Stop for review.

Do not stage, commit, push, merge, migrate the protected recording, begin CI, prepare the final report/video, or submit to Canvas.

Report:

- focused actual-historical browser result;
- screenshot path/hash and visual inspection;
- exact Yahoo snapshot metadata and hashes;
- exact run results;
- prior offline totals: 301 backend, 101 frontend, 15 Playwright;
- any additional focused check results;
- zero new provider calls;
- protected database preservation;
- listener cleanup;
- exact changed-file scope;
- full git status;
- suggested commit subject:

Add bounded Yahoo historical backtest evidence
