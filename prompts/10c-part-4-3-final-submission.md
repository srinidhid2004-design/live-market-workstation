Continue with Prompt 10C: final Part 4.3 video, report, publication, merge, and submission preparation.

TIMEBOX AND SCOPE

Complete within 90 minutes, excluding only the time I need to record and upload the video.

Do not implement any new feature, provider, model, indicator, ticker, agent, schema, dependency, or UI redesign. Do not refactor working code. The feature scope is frozen.

STARTING STATE

Feature:
feature/assignment-4-part-3

Expected feature commit:
58cae98c58e00edbf66802b1df9a8f995701df5d

Expected main:
659a77b8c610b1f916aed5e661f696d1c4fc4d50

Expected hosted workflow:
Windows deterministic checks #17
https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48554523525

Run #17 is fully green in both the application and isolated clean-checkout jobs with 17/17 Chrome tests and successful cleanup.

Prompt 10B live evidence is already published. Preserve it exactly.

FINAL VIDEO REQUIREMENT

Prepare one accessible 30–60-second Part 4.3 video that demonstrates the real running Vue application and all required Part 4.3 capabilities.

The video must visibly establish:

- saved actual Yahoo AAPL market context
- completed-candle SMA 5/20 signal
- live OpenAI provider state
- checked AI decision
- explanation/confidence
- action or safe skip
- resulting simulated-account state
- grounded chatbot response
- actual chart-image vision interpretation
- two-way live audio
- visible user/assistant transcript
- audible model speech
- “simulated only/no broker/no real money” status

Do not show:

- PowerShell
- API key entry
- password manager
- private paths
- DevTools
- cookies or authorization headers
- raw provider payloads
- unrelated browser tabs or personal information

LIVE VIDEO AUTHORIZATION

I authorize exactly one fresh video-preparation live pass containing:

- one decision/bot request
- one grounded chat request
- one chart-vision request
- one Realtime audio session

No retry or extra diagnostic provider request is authorized.

Use:

- Responses: `gpt-6.2-sol`
- Vision: `gpt-6.2-sol`
- Realtime: `gpt-realtime-2.1`

Use the existing ignored secure launcher. Never inspect, print, persist, log, commit, screenshot, or request my API key. I will paste it only into the hidden `Read-Host -AsSecureString` prompt.

Before asking me to launch:

- verify expected branch/HEAD and refs
- verify tracked worktree/index clean
- verify protected hashes
- verify free ports
- verify launcher ignored and safe
- verify no stale owned roots/processes
- prepare an ignored recording checklist and any strictly local browser-arrangement helper
- make zero provider calls during preparation

LIVE PREPARATION

After I launch and reply `ready`, use the smallest controlled sequence:

1. Run one checked bot cycle.
   - Accept HOLD or safe skip.
   - Never retry to force BUY/SELL.

2. Ask one chat question:
   “What data and safety checks affected this simulated decision?”

3. Run one actual chart-image vision interpretation.

4. Arrange the AI assistant UI so the source, SMA, decision, simulated result, chat, and vision results can be shown with minimal scrolling.

5. Start one Realtime audio session with exactly one Connect action.
   - Prove one frontend request, one backend route, and one upstream exchange.
   - Ask me to permit the microphone if required.
   - Do not ask the spoken question until recording starts.

6. Tell me when the screen is ready to record.
   - Do not start/stop my recorder without telling me.
   - Do not press the launcher cleanup Enter.

RECORDING SEQUENCE

Target 50–58 seconds:

- 0–7 seconds:
  Show saved Yahoo AAPL source, completed-candle SMA 5/20 signal, live provider status, and simulated-only label.

- 7–18 seconds:
  Show the checked model decision, explanation/confidence, validation, action or safe skip, and resulting simulated account.

- 18–28 seconds:
  Show the grounded chatbot response and its workstation/account grounding.

- 28–38 seconds:
  Show the actual chart-image vision interpretation and explanatory-only label.

- 38–58 seconds:
  Show the connected live-audio state. Tell me to ask aloud:
  “What is the current AAPL SMA signal, and is any real money involved?”
  Capture microphone input, audible model speech, visible transcript, simulated-only statement, and clean session state.

Do not repeat a provider action solely because the recording was imperfect. If a live integration fails, stop and preserve the truthful result instead of issuing another request without authorization.

AFTER RECORDING

Once I confirm the recording is saved:

- tell me when to press Enter in the launcher
- require normal `finally` cleanup
- verify owned closure
- verify disposable data removed
- verify key absent from environment/processes/files/logs
- verify ports 8000/5173 refused with no listeners
- verify protected hashes unchanged and no sidecars

Then instruct me to upload the single video to Google Drive, set:
`Anyone with the link — Viewer`

Wait for me to provide the final video URL.

Do not commit or merge while the video URL is pending.

VIDEO VALIDATION

After I supply the URL:

- verify unauthenticated access
- verify MIME is video
- verify duration is between 30 and 60 seconds
- verify it demonstrates the required application features
- verify audio contains no secret/private information
- record filename, duration, size, and SHA-256 when safely obtainable
- do not download merely to bypass access restrictions

REPORT

Update root-level `report.md` for Part 4.3.

The report must include:

- what was completed
- architecture and design decisions
- exact model context for decision, chat, vision, and audio
- strict model-response and application validation
- how SMA and AI combine
- why the action executed or skipped
- simulated account result
- grounded chatbot behavior
- actual chart-image vision behavior
- live two-way audio behavior
- mocked failure tests versus live-provider evidence
- invalid response, unavailable provider, stale context, duplicate action, and audio failure behavior
- secret handling
- test and CI results
- remaining limitations
- process account
- repository URL
- assessed feature commit
- final video URL
- supporting documentation/evidence links
- explicit all-trading-is-simulated statement

Update only necessary continuity/publication documentation. Preserve previous Part 4.1 and Part 4.2 history and evidence.

FINAL FEATURE PUBLICATION

Run documentation links, privacy/credential scans, preservation, relevant tests, `git diff --check`, and exact Git-scope review.

Stage only reviewed final Part 4.3 report/documentation changes.

Commit with:
`Finalize Assignment 4 Part 3 submission`

Push only the feature branch and monitor its hosted workflow. Require both application and isolated jobs green with cleanup.

Do not merge if feature CI fails.

MERGE

After final feature CI is fully green:

- verify main remains at the expected starting commit
- switch to main
- pull `origin/main` with `--ff-only`
- merge using:
  `git merge --no-ff feature/assignment-4-part-3 -m "Merge Assignment 4 Part 3"`
- push main
- monitor the main-branch Windows workflow to completion
- require both jobs and cleanup green
- do not rewrite history, force push, or push tags

FINAL ACCEPTANCE

Require:

- public repository accessible
- public report accessible
- assessed commit accessible
- video accessible without authentication
- local/tracking/remote main matched
- feature refs matched
- clean worktree/index
- protected hashes unchanged
- no sidecars
- ports 8000/5173 clear
- no owned processes
- no API key or private path in Git or evidence

Return:

- final feature/documentation commit
- merge commit
- feature and main workflow URLs/results
- public repository URL
- public report URL
- video URL and verified duration
- Canvas-ready absolute `report.md` path
- exact remaining manual Canvas step

Canvas upload remains manual. Do not submit on my behalf.
