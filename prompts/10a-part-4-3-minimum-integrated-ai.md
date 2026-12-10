Implement Prompt 10A: the minimum complete integrated core for Assignment 4, Part 3.

TIME AND SCOPE ARE CRITICAL. I must submit by 12:00 PM today. Do not create a planning-only checkpoint. Inspect briefly, implement immediately, and stop only at the working mocked/core checkpoint described below.

Repository:
<project-root>

Starting requirements:
- Begin from clean `main`.
- Expected `main` commit:
  659a77b8c610b1f916aed5e661f696d1c4fc4d50
- Verify local, tracking, and actual remote main before changing anything.
- Create and use:
  feature/assignment-4-part-3
- Preserve all Part 4.1 and Part 4.2 evidence, databases, hashes, report history, CI safeguards, offline enforcement, and cleanup behavior.
- Do not modify, rewrite, merge, or push `main`.
- Save a public-safe copy of this complete prompt as:
  prompts/10a-part-4-3-minimum-integrated-ai.md
- Remove any private absolute path from the public prompt copy only.
- Never stage or publish an API key, token, private path, raw provider response, microphone recording, or browser profile.

HARD MINIMUM SCOPE

Implement exactly one AAPL workflow containing every required Part 4.3 component:

1. Decision API
2. Checked automated simulated action
3. Grounded text chatbot
4. Chart-image vision interpretation
5. Two-way live browser audio
6. Required mocked failure checks
7. Clear frontend evidence

Do not implement:
- multi-ticker scanning
- multi-agent coordination
- additional indicators
- real brokerage
- real-money trading
- web search
- long-term conversational memory
- optional model tools
- unrelated refactoring
- visual redesign
- new database architecture unless strictly unavoidable

PROVIDER AND DEPENDENCY RULES

Use OpenAI as the single provider.

Use the existing pinned `httpx` dependency for backend HTTPS calls. Use native browser WebRTC for audio. Do not add the OpenAI SDK, Agents SDK, a WebRTC library, or any other dependency unless direct HTTP is demonstrably impossible. If a dependency becomes necessary, stop and explain before changing any lockfile.

Verify the current official OpenAI documentation before implementing:
- Responses API for text, structured output, and vision
- strict JSON-schema output for the trading decision
- current server-mediated WebRTC/live-session flow for browser audio
- currently available model names

Keep model names configurable through environment variables. Do not guess that a model is available to this API organization. Do not use deprecated Assistants APIs.

SECURITY

The standard project API key must remain backend-only.

Read it only from `OPENAI_API_KEY`. Never return it to Vue, write it to SQLite, print it, log it, store it in Git, put it in a URL, or expose it in an exception.

For live audio, have the browser send its SDP offer to a backend endpoint. The backend must exchange it with the current OpenAI live-session endpoint using the backend-held key and return only the SDP answer/session-safe information.

Create an ignored local PowerShell launcher or helper that prompts me securely for the key at runtime. It must not persist or echo the key. Add no secret to GitHub Actions.

All automated tests and GitHub Actions must use injected deterministic fake providers and make zero external requests. Live-provider mode must require an explicit environment flag in addition to the key.

BACKEND

Create a small provider boundary with:
- a deterministic fake provider for tests
- an OpenAI HTTP provider for explicitly enabled live use
- bounded timeouts
- zero automatic retries for trading decisions
- sanitized error results

Add `/api` endpoints for:

A. Decision/context
- Build a compact context from genuine saved Yahoo AAPL data already in the project.
- Use the latest eligible completed candle or a selected completed historical prefix.
- Include SMA 5/20 values, crossover/side, source and candle timestamps, simulated-account cash, position, average cost, realized/unrealized P&L, and a server-generated context/version identifier.
- Return or display the exact sanitized context supplied to the model.

Require strict structured output:
- decision: `buy`, `sell`, or `hold`
- concise explanation
- confidence bounded from 0 through 1

The model must not choose arbitrary symbols, prices, order types, or quantities.

B. Checked automated bot cycle
- One request obtains the model decision, validates it, applies application rules, and either submits a simulated action or records a skip.
- BUY may act only when the completed-candle SMA crossover is upward and account/risk rules permit it.
- SELL may act only when the completed-candle SMA crossover is downward and shares are available.
- HOLD, disagreement, unavailable model, invalid response, stale context, duplicate request, unavailable eligible next fill, or failed validation must skip safely.
- Use a small fixed server-controlled quantity, preferably one share.
- Reuse the existing simulated accounting/order/fill path. Do not create competing accounting math.
- Preserve next-eligible-candle execution and no-lookahead behavior.
- Require idempotent request IDs and reject stale context versions.
- Every result must show:
  model decision
  explanation
  SMA signal
  validation outcome
  action taken or skipped
  skip reason when applicable
  resulting simulated-account state
- All trading remains simulated. Add no broker code.

C. Grounded chatbot
- Answer questions using only a bounded snapshot of current workstation data, SMA state, simulated account, recent orders/fills, P&L, and latest bot result.
- Show the sanitized grounding context.
- Chat is read-only and cannot place orders.

D. Vision
- Accept an actual image captured from the application’s chart—not a hard-coded verbal description.
- Send that image plus minimal chart metadata to a vision-capable Responses API model.
- Show the returned interpretation and exact sanitized metadata.
- Vision is explanatory only and cannot place orders.

E. Live audio
- Provide the server-mediated WebRTC session exchange required by current official OpenAI documentation.
- Ground session instructions in a compact workstation/account snapshot.
- Audio is explanatory only and cannot place orders.
- Bound session setup and return sanitized failure codes.
- Do not store raw audio.

FRONTEND

Add one focused, accessible “AI Trading Assistant” area to the existing Vue application.

It must show:

1. Provider state:
   mocked, live, unavailable, connecting, connected, or failed.

2. Checked bot:
   - “Run checked AI bot cycle” button
   - sanitized context sent
   - model decision and explanation
   - completed-candle SMA signal
   - action taken or skipped and reason
   - resulting simulated-account state
   - conspicuous “Simulated only — no broker or real money” label

3. Chat:
   - one text input
   - send button
   - bounded visible history
   - grounding/source summary
   - disabled/error state when provider unavailable

4. Vision:
   - capture or provide the actual rendered chart image
   - “Interpret chart” button
   - returned interpretation
   - visible note that vision is explanatory and cannot trade

5. Audio:
   - Connect
   - Disconnect
   - microphone/session state
   - user and assistant transcript
   - visible error/recovery state
   - no auto-connect; microphone access must follow a user action

Keep all controls keyboard accessible. Do not perform live calls on page load.

TESTING

Add deterministic backend, frontend, and browser tests covering at least:

- valid buy/hold/sell model result parsing
- malformed JSON or schema-invalid model response
- refusal/incomplete output
- provider timeout/unavailable service
- SMA/model disagreement produces a skip
- stale context rejected
- duplicate request does not create a second order/fill
- no-lookahead/next-eligible-fill behavior preserved
- chatbot receives bounded real workstation context and cannot trade
- vision receives actual image bytes and cannot trade
- audio-session creation failure is shown and leaves the account unchanged
- missing API key disables live mode safely
- no provider request occurs in default tests or CI

Use fake-provider fixtures. Do not weaken existing assertions, deadlines, offline guards, safety checks, or cleanup checks.

WORK METHOD AND TIME CONTROL

- Use at most three parallel read-only review agents if they materially shorten wall-clock time. Keep implementation ownership with the main agent.
- Run targeted tests first.
- Use no more than three source-correction cycles for the same failing acceptance check.
- Do not repeatedly rerun the entire Part 2 suite while focused tests are failing.
- Once focused checks pass, run the relevant backend suite, frontend checks, ESLint, production build, browser coverage, preservation checks, and `git diff --check`.
- Stop unrelated polish immediately.
- Provide a concise progress update at least every 20 minutes.
- If implementation cannot reach the mocked working checkpoint within four hours, stop and report the smallest missing requirement instead of expanding scope.

DOCUMENTATION

Update:
- README.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md
- AI-USE.md if its existing structure requires the Part 3 distinction

Document:
- information sent to each model capability
- response received
- application checks before simulated action
- how SMA and AI agree or disagree
- completed-candle and next-open assumptions
- mocked versus live evidence
- all failure behavior
- simulated-only limitation
- secret-handling procedure

Do not finalize `report.md`, record the video, merge, or submit during this prompt.

CHECKPOINT ACCEPTANCE

The checkpoint is complete only when:

- decision, bot, chat, vision, and audio UI paths exist
- all five work with deterministic fake providers
- checked bot action/skip behavior is understandable
- invalid output, unavailable service, stale context, duplicate action, and audio failure are tested
- account state remains unchanged after rejected/failed interactions
- targeted browser coverage passes
- normal tests make zero external requests
- existing Part 2 protected data remains unchanged
- ports 8000 and 5173 are released
- no secret is present in Git, logs, documentation, database, or browser state
- worktree scope is fully reported

If those conditions pass:
- commit the reviewed feature work with a concise subject
- push only `feature/assignment-4-part-3`
- monitor its hosted workflow
- do not merge
- prepare the exact ignored secure launcher command for the next live-provider evidence prompt

Stop for review and report:
- commit SHA and workflow result
- tests/checks passed
- exact changed-file scope
- exact mocked features proven
- live features still needing proof
- the secure next command I must run
- estimated time remaining
