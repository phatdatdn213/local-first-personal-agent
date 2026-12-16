# Personal OS — acceptance ledger and canonical handover

## Dedicated Personal OS activation — 2026-09-17

FACT: user explicitly approved the pending Keychain backup and Personal OS
activation. One new private encrypted archive was created at
`data/personal-os/backups/ux-preactivation-20260917.posbackup` (0600), with
successful temporary restore/readback verification; no production restore.
Before activation, receipt inspection found applied=2 and no prepared/claimed
receipt. This existing history was preserved, even though the runtime was
described as empty. Installed LaunchAgent argv and KeepAlive=false were verified.

The identity-checked supervisor received one graceful stop, all owned processes
stopped, and ports 8766/5686/5687/8782 were free before one LaunchAgent start.
PID 1412 → 46548. Initial observation was STARTING; no second start or retry was
sent. Terminal result PASS: RUNNING, identity verified, Assistant/n8n/tunnel
health all true, intake ready, unfinished n8n executions=0. Startup made 58
readiness GET probes; final verification made three health GETs and four other
read-only GETs. Dashboard and fingerprinted Personal OS module bytes match the
qualified source; unauthenticated capabilities returned 401. Main 8000 health
remained 200. Receipt logical hash is unchanged.

[Preflight](qualification-runs/personal-os-production-20260917/preflight.json),
[backup](qualification-runs/personal-os-production-20260917/backup.json),
[clean stop](qualification-runs/personal-os-production-20260917/stop.json), and
[terminal activation](qualification-runs/personal-os-production-20260917/activation.json)
are sanitized evidence. Source release is `4fe7847` (production code unchanged
from qualified `3be61d6`). Archive and credentials are not committed.

Counts this follow-up: one encrypted backup, one stop, one start, zero lifecycle
retries, zero agent business POST/note writes, zero live inference, zero push.
AI_INFERENCE: both production runtimes now serve the qualified code within the
read-only acceptance scope. RISK/OPEN_ISSUE: authenticated real-business flows
and reboot were not re-qualified in this activation; historical 44 evidence
mismatches remain unrecovered. No source/config/schema/dependency changes.
This entry resolves the pending backup/restart item in the preceding record.


## Main production activation — 2026-09-17

FACT: user authorized production activation and commits after offline acceptance.
All 1,084 files in the qualified review tree matched the canonical worktree;
473 changed paths were staged explicitly and the index tree matched the review
commit before fast-forwarding `main` to `3be61d6`. No working file was overwritten.
Main dashboard job `com.troly.local.private-runtime` received one graceful SIGTERM,
completed clean backend/Serve cleanup, then one start; PID 25032 → 45543.
Terminal state: backend/Serve online, Funnel offline, incident none.

Read-only acceptance PASS: health/dashboard/versioned module 200; stale release
404; unauthenticated `/access-capabilities` 401. Chromium loaded 160 fingerprinted
assets with no JavaScript errors, external requests or non-GET requests. Served
fingerprint matches committed source. Probe-only corrections are preserved: the
first text assertion omitted the UI bullet; an incorrect capabilities URL returned
403 before the correct URL was verified. No runtime retry or code fix was needed.
Evidence: [activation](qualification-runs/production-20260917/activation.json),
[terminal browser](qualification-runs/production-20260917/browser-terminal/browser.json).

Counts: one stop, one start, zero agent business writes, zero live inference,
zero push. Standard startup performed its configured encrypted backup and
preflight; no manual `.env` or secret inspection. Source/test bytes are unchanged
from the 1,781 Python / 668 JS offline gate below.

OPEN_ISSUE: dedicated Personal OS runtime (8766, n8n 5686, tunnel 8782) was checked
read-only: all healthy, identity verified, intake ready, zero unfinished n8n work,
and receipt counts applied=2 with no prepared/claimed receipt. It remains on its
existing process; a new encrypted backup and its restart await the requested
explicit Keychain backup permission. Authenticated real-business UX was not
exercised. Historical 44 artifact mismatches remain unrecovered as recorded below.


This file is the canonical maintained Personal OS handover in the Assistant
repository. Root PROJECT_STATUS.md and docs/PERSONAL_OS_INTEGRATION.md point here;
root has no Git repository. Private historical working papers remain local and
are not the current acceptance ledger. No duplicate ongoing status updates.

## R0–R4 current technical closeout — 2026-09-17

FACT: real Chromium A-cache → leaf-only B-release transition passed (160 warm
cache hits); one Todo-complete proposal, shared module state, no auto-approve/chat.
Fresh positive/negative browser gates passed. Full Python **1781**, JS **668**,
Orchestrator **534**, root **31** and static gates passed. Independent local commits
on `refactor/personal-os-r0-r4` preserve the original worktree; no push/production
activation. AI_INFERENCE: technical/offline plan acceptance is supported.
RISK/OPEN_ISSUE: 44 historical artifact hash mismatches remain unrecovered; unique
per-run output and collision tests prevent further overwrites. Production is separate.
[Current closeout, commits, commands, counts and provenance](REFACTOR_R0_R4_CLOSEOUT.md).

## Asset/API/approval refactor R0–R4 — 2026-09-16

FACT: fingerprinted frontend snapshot, explicit resource/Todo/Calendar routers and
ordered approval dispatch implemented. Full Python **1780**, JavaScript **667**,
Orchestrator **534**, root **31** passed; static gates and OpenAPI equality passed.
Synthetic browser journeys/negative cases passed; 117 layout cells and 9 focus checks.
No production activation/restart, inference, commit or push. AI_INFERENCE: evidence
supports the checked offline scope. RISK/OPEN_ISSUE: production candidate remains
unqualified; a harness output collision overwrote historical UX screenshots/result
and original artifact bytes have not been restored. The new evidence is in its own
folder; do not treat colliding old-folder files as original historical evidence.
[Review, commands, exact files, counts and incident](REFACTOR_R0_R4_REVIEW.md).

## Todo preview cache fix — 2026-09-16

FACT: tái hiện dashboard online nhưng Hoàn thành không mở preview với cache
module cũ. Cập nhật version chuỗi import và thông báo pending/error; cùng fixture
sau sửa mở preview 60 ms, một proposal, chưa approve completion. JS 667 passed;
hai synthetic stores đã dọn. AI_INFERENCE: khớp triệu chứng trước duyệt người
dùng mô tả; RISK/OPEN_ISSUE: chưa xác minh tab thật, cần reload. Phiên sửa này
không restart/production write/model call. [Report và file manifest](todo-preview-cache-20260916.md).

## Main dashboard restart — 2026-09-16

FACT: user authorized restarting main port 8000 after new `personal-os.js`
returned 403 under the old process static allowlist. First kickstart failed
Serve preflight: its old foreground proxy survived. Exact orphan group
7820 (members 7820/7822, target 127.0.0.1:8000) was terminated and empty Serve
configuration verified; one recovery start reached backend/Serve online,
Funnel offline. Final health and module GETs returned 200, no JavaScript errors;
fresh unauthenticated browser reached “Chưa kết nối” instead of hanging.
AI_INFERENCE: module bootstrap blockage resolved. RISK/OPEN_ISSUE: user's
authenticated tab still needs reload; this is not complete UX production
qualification or activation of separate Personal OS runtime 8766.
Two kickstarts, one scoped orphan cleanup, zero agent business requests/model
calls; standard startup handled its existing backup/credential/preflight flow.
No implementation changed or offline suite rerun. Evidence:
[restart result](dashboard-restart-20260916.json). Prior manifest is the earlier
source-review snapshot; this follow-up adds only this ledger entry and result.

## Current source review — UX refactor; offline/synthetic accepted

FACT (2026-09-15): thực thi REFACTOR_UX_PLAN trên baseline `487bea3`:
expiry/readiness, runtime ownership, safe review/error, Calendar/Todo terminal
readback, timezone, responsive navigation/forms và dashboard local-human.
1743 Python và 665 JavaScript tests passed; static checks passed. Browser
synthetic: 135 layout/form cells, 108 screenshots, 9 focus-return checks;
business journeys/readback có terminal evidence. Chi tiết, failure history,
counts, exact changed files/hashes và activation/rollback:
[UX refactor review](UX_REFACTOR_REVIEW.md).

AI_INFERENCE: đạt phạm vi implementation/offline/synthetic của plan.
RISK: working tree mới sẽ được đọc ở startup tiếp theo; runtime thật chưa được
restart/qualified với code này. OPEN_ISSUE: production/real-use bản UX mới
CHƯA ĐẠT vì chưa thực hiện; chưa commit/push/activation. Production lifecycle,
business writes, live inference, real-data test, .env/Keychain access: 0.
Acceptance reboot dưới đây chỉ áp dụng phiên bản lịch sử đã được kiểm tra.

## Prior production acceptance — authorized A/B/C/D delivered; reboot/login verified

FACT (2026-09-15): a new actual reboot with repaired code `82119b3` passed
qualification. The boot marker changed since the failed reboot; launchd ran the
job once, owns the new supervisor, and the process identity is verified. All
three health GETs passed (Assistant 8766, n8n 5686, tunnel 8782). Installed plist
and reviewed code hashes match. Note and receipt rows are unchanged; no
prepared/claimed receipts; retention guard allows intake. The agent issued no
start/restart, business POST, note write, secret read or model call in this check.
Evidence: [successful reboot](reboot-repaired-qualification-result.json).
The prior failed attempts remain historical and are superseded only for this
successful reboot/login qualification.

| Acceptance layer | Accepted scope |
|---|---|
| Offline implementation | Reviewed local context/CLI, approval, recovery and runtime code; latest 27 targeted / 1731 full Python checks passed |
| Synthetic integration | Source selection → T08 → T11 → full diff → approve-once → canonical readback; negative and rendering tests |
| Production operation | Dedicated runtime activation, encrypted backup verified through temporary restore, retention guard and one real reboot/login |
| Real-use acceptance | Historical ChatGPT inbound T11 applied to the one allowed note; no new business write during reboot checks |

AI_INFERENCE: these results satisfy the updated plan's authorized acceptance
layers. They do not establish a real ChatGPT T08 journey or unattended pre-login
service. RISK: KeepAlive=false intentionally requires operator review after a
failure; retention is a sampled intake guard, not a guaranteed deletion deadline.
OPEN_ISSUE outside this accepted scope: current local_only T08 cannot leave the
machine, physical production CLI business use is untested, and production
restore remains separately authorized. No additional user action is required
to close this plan's authorized acceptance scope.

This final continuation changed documentation/evidence only. Three explicit
health GETs; 103 internal startup probes recorded by the automatically started
supervisor. No tests rerun because implementation is unchanged; JSON/hash and
`git diff --check` validation passed. Current checklist:
[plan acceptance](plan-acceptance-result.json). Historical checkpoints follow.

## Earlier repair activation — reboot qualification was pending

FACT (2026-09-15): an actual reboot changed the boot marker and launchd ran the
installed job, but startup failed. A separately approved diagnostic launch
identified `n8n_readiness` timeout with both child processes alive. One bounded
n8n-only diagnostic returned unreachable at 15.1s and HTTP 200 at 45.2s, then
stopped its owned process cleanly. Existing n8n key retrieval and version probes
passed. Raw startup output was discarded; only fixed marker categories retained.

The repaired supervisor gives n8n 120 seconds (Assistant remains 45 seconds),
polls at one-second intervals and explicitly bypasses proxies for loopback.
There is no process restart loop or business retry. Failures now record fixed
codes, phase, child exit codes and probe count, and exit nonzero to launchd.
27 targeted Python and 1731 full tests passed, with one existing Starlette/httpx
warning; Ruff, format, Mypy runtime and git diff --check passed.

FACT: one approved activation of the repaired job reached RUNNING after 62.3s.
Three health GETs passed; launchd PID matches the fresh supervisor identity.
Note and receipt hashes are unchanged, with no prepared/claimed receipts.
The runtime remains online. Evidence: [activation](reboot-fix-activation-result.json),
[tests](reboot-fix-test-result.json), [original reboot failure](reboot-qualification-result.json),
[diagnostic launch](reboot-diagnostic-result.json),
[n8n startup diagnostic](n8n-startup-diagnostic-result.json).

AI_INFERENCE: observed startup latency supports increasing the prior 45-second
budget; the original cold-boot log is insufficient to prove its exact cause.
No proxy was configured in the diagnostic environment, so proxy bypass is a
preventive correction, not a proven root cause. RISK/OPEN_ISSUE: a new actual
reboot/login with the repaired code remains required. Manual activation does
not supersede the failed reboot acceptance. Save work, reboot and log in, allow
up to three minutes for startup, then request read-only verification.

Counts during this reboot investigation: 2 individually approved launchd
kickstarts, 1 separate n8n start/stop, 8 explicit health GETs (3 initial, 2 n8n,
3 final), 0 business POSTs/note writes. Startup supervisor probes are separate:
179 in the diagnostic failure, 43 in the repaired activation; the original
pre-instrumentation reboot probe count is unknown. Existing Keychain reads were
explicitly authorized; .env was not accessed. No raw log/credential retained,
no package/app/workflow changes, no production restore/purge, no push/tag.
Synthetic test stores cleaned; verified backup and repaired runtime retained.

## Earlier login check — CHƯA ĐẠT, 2026-09-15

FACT: after the user reported login, all three health GETs passed and the note
and receipt hashes remained unchanged, with zero prepared/claimed receipts.
However, the expected launchd job is absent in both gui and user domains;
supervisor PID/start identity and boot marker are unchanged. The console session
is reported as Aug 29 23:26, before the LaunchAgent installation. Plist syntax,
file hash/mode, executable/script and console UID checks pass; no explicit
disabled-job entry was found. No lifecycle, secret access or business writes.
Evidence: [login qualification result](login-qualification-result.json).

AI_INFERENCE: the observed state is consistent with screen unlock or application
sign-in rather than ending the macOS session; it does not establish the cause
with certainty. RISK/OPEN_ISSUE: login startup remains CHƯA ĐẠT until an actual
new macOS session and successful terminal checks. Save work and use Apple menu
Log Out (not Lock Screen), then log in, or restart the Mac and log in. No blind
bootstrap/restart or business replay was attempted to substitute for this test.

## Latest continuation — synthetic CLI accepted; login installation verified

FACT (2026-09-15): the actual interactive CLI now has an integrated synthetic
qualification through the actual API/services and temporary receipt/note store:
source selection → T08 → entered multiline Vietnamese result → PREPARED → full
exact diff/base hash → approve-once → APPLIED canonical readback. No fake business
responses are used. The CLI never approves; the independent review step does.
20 handover Python tests and 11 approval-view JavaScript tests passed. Ruff
check/format and git diff --check passed; one existing Starlette/httpx warning.
No application code changed or full gate repeated for this test/docs continuation.

FACT: after system-install approval, one reviewed user LaunchAgent file was
installed and its hash/mode verified. No bootstrap, stop/start, Keychain read,
business request, note write or reboot occurred in this continuation. Current
supervisor identity and unchanged note/receipt hashes were checked read-only;
no prepared/claimed receipts. The launchd job is intended for the next login.
Evidence: [installation](login-install-result.json),
[scope and rollback](login-install-request.json),
[acceptance checklist](plan-acceptance-result.json).

AI_INFERENCE: the new CLI journey is qualified at the synthetic integration
layer; the deployed source API was separately verified in stage 1. Neither
establishes physical production CLI use. RISK: user login/Keychain availability
can prevent startup; KeepAlive is false, so failure will not auto-restart.
OPEN_ISSUE: an actual user-controlled logout/login or reboot and post-login
verification are still required to qualify startup. T08 remains local-only;
real ChatGPT T08 egress is outside the current data authorization.

## Current state — stage 1 activated, 2026-09-15

FACT: User confirmed stage 1 of activation-request.json. Reviewed code commit
`12995b3` is loaded in the dedicated runtime. One encrypted backup was created
and verified through temporary restore; one owned stop and one start completed.
Fresh ownership verification and all three explicit health checks passed
(Assistant 8766, n8n 5686, tunnel 8782). No automatic restart or business replay.
Authenticated local sources GET returned exactly the existing one-note binding
with LOCAL_ONLY_NO_EGRESS. One local stdio catalog read matches the reviewed T11
catalog; this is not a new ChatGPT end-to-end test. Note and receipt row hashes
are unchanged; no business POST, approval or note write was performed.

FACT: Existing Keychain credentials and tunnel file reference were used under
this approval; .env was not accessed. The private backup remains at
`data/personal-os/backups/handover-preactivation.posbackup` with mode 0600.
Evidence: [stage 1 terminal result](activation-stage1-result.json). The original
approval request and manifests remain historical review artifacts; this result
records the later authorization and current deployment state.

AI_INFERENCE: Read-only checks establish deployment availability and loaded local
source API, not real-use acceptance for the new CLI. Historical T11 acceptance
remains valid. RISK: in-memory proposals do not survive restart; retention is a
sampled intake guard, not guaranteed deletion. OPEN_ISSUE at stage 1: optional login/reboot
autostart was not installed or qualified (installation superseded above); no new production T08/CLI business test.
T08 remains local_only and is not authorized for ChatGPT Work egress.

Explicit post-start audit used 3 health GETs, 1 authenticated GET and 1 catalog
read. Internal startup readiness polling also ran; its exact count was not
instrumented. Thus the three-GET audit cap is verified, but a cap counting all
startup probes is not evidenced. First state-only observation was STARTING;
later inspection showed RUNNING without repeating the start command.

## A — Nhận và áp dụng T11 cho một note Personal OS

FACT: historical real-use acceptance on 2026-09-14 is APPLIED_VERIFIED:
ChatGPT → MCP/tunnel/n8n → local exact diff → user approve-once → canonical note
readback. Evidence: manual-chatgpt-applied-result.json. Only the existing note
20_PROJECTS/AI_AGENT/TASK_NOTES/PERSONAL_OS_CONNECTION.md, section Kết quả công việc.
2026-09-15 read-only audit confirms current note hash equals terminal evidence
and that request's receipt is still applied. This is not a fresh live execution.
Dedicated runtime: Assistant8766, n8n5686, tunnel8782; API authentication uses
the dedicated `PERSONAL_OS_API_KEY` in private `.env`, never the main port-8000
`API_KEY`; remaining runtime secrets stay in Keychain. Pending UI is per
authenticated browser tab.

FACT: Assistant baseline 1df4853, 15 modified tracked files and 30 untracked
files (25 documentation/artifacts + 5 implementation/test files); Orchestrator
5a74cf9 remains clean. No discarded remote_project_write experiment restored.
A checkpoint commits reviewed code/tests, schemas, inactive workflow, catalog,
and minimal terminal evidence. Private installation config, raw histories,
payloads, backups, runtime DBs, logs and credentials remain outside Git.
The runtime script currently requires the existing private installation files;
checkout alone is not production provisioning authority.

A checks (2026-09-15, repository working directory):
- PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q tests/test_personal_os.py tests/test_personal_os_runtime.py tests/test_context_exchange.py tests/test_context_exchange_api.py tests/test_mcp_secretary_n8n.py tests/test_phase27_n8n_workflow.py — 96 passed, one existing Starlette/httpx deprecation warning.
- node --test tests/js/approval-view.test.mjs — 11 passed.
- .venv/bin/ruff check src tests scripts/personal_os_runtime.py — passed.
- .venv/bin/ruff format --check src tests scripts/personal_os_runtime.py — 303 unchanged.
- .venv/bin/mypy — 167 source files passed.
- git diff --check — passed. No repeated full release or live gate.
See handover-a-manifest.json for exact file hashes (manifest excludes itself).

## Remaining acceptance — before stage 1 activation

B: runtime availability/reboot, bounded n8n retention and complete selected-note,
recovery-sibling + receipt + configuration recovery require separate evidence.
C: T08 → Work → T11 user journey is not yet accepted. Current T08 is local-only;
no tunnel export, no manual cloud copy, no automatic Chat/Work handoff or Sources
sync. Company/customer data remains forbidden. CUTOVER_ACTIVE is not reopened.
D: distinguish offline implementation, synthetic integration, production
activation and real-use acceptance; no single blanket completed status.

AI_INFERENCE: real T11 success supports only the exact accepted binding. It does
not establish why the earlier OpenAI safety block occurred. Historical failed or
pending checkpoints remain historical, superseded only for the successful test.
RISK: pending sessions are in memory; restart does not resume proposals. Consumed
receipt history must survive restore; local n8n may retain parent payload even
when save settings are disabled. Single writer required around note replacement.
OPEN_ISSUE: current live readiness, reboot, recovery and T08 egress are not inferred
from yesterday's PID or successful write.

Initial task permissions (superseded for stage 1 by confirmation below): offline implementation/tests and local reviewed commits only.
No .env/secret access, production write/lifecycle, inference, app/workflow change,
autostart install, package install, push or tag. Prepare exact approval artifacts
for those steps while completing independent authorized work.

## B–C–D offline checkpoint — 2026-09-15 (historical pre-activation)

A checkpoint: `d017149` (29 files; exact historical manifest beside this file).

| Acceptance layer | Result | Limit |
|---|---|---|
| Offline implementation | PASS: local context service/API + interactive CLI, one-shot T11, recovery archive/clone, lifecycle and retention guards | Code not loaded into the current runtime |
| Synthetic integration | PASS: 115 targeted / 1726 full Python; 17 approval JS; 1 installed n8n method characterization | In-process API/CLI and synthetic sinks, no new live service or inference |
| Production activation | Pending for new B/C code and optional login startup | Separate approval required; existing T11 runtime left unchanged |
| Real-use acceptance | T11 one-note APPLIED_VERIFIED remains valid | New CLI, reboot and ChatGPT T08 journey not accepted |

FACT: current note/receipt still match historical applied evidence. Fresh safe
health reads succeed on 8766/5686/8782 with expected supervisor present. Current
n8n workflow active; parameters, credential IDs and connections match the private
export. Only the inbound credential's display name differs; no credential value
was inspected. This harmless label difference is recorded, not overwritten.
Current n8n payload rows=0; this does not overturn the earlier retention finding.

FACT: new synthetic tests cover local source selection, source/hash generation,
T08-to-T11 identity, authority/injection denial, exact diff/readback, stale input,
duplicate/restart denial, partial failure, encrypted backup and old-snapshot
restore preserving consumed receipts. CLI uses hidden authentication input and
requires no user-generated JSON/hash. No new model or provider implementation.
Base SHA-256 is now explicit in the existing local approval presentation.

B retention mitigation is a sampled intake stop/review threshold, not deletion.
B recovery is a temporary clone with merged consumed history; no production
restore or purge is provided. Reboot/OS install stays unqualified. C is a local
human work journey: the current local_only T08 cannot enter ChatGPT Work Local
or Cloud, so real ChatGPT T08 remains blocked by data policy, not a missing test
approval. The earlier accepted inbound T11 path remains intact.

Evidence: [handover-bcd-result.json](handover-bcd-result.json),
[file manifest](handover-bcd-manifest.json), [runbook](RUNBOOK.md),
[bounded activation request](activation-request.json).

Validation commands: Python targeted command is in result JSON; full gate
`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q` → 1726 passed, one
existing Starlette/httpx warning, 33.15s. `node --test tests/js/approval-view.test.mjs
tests/js/approval-runtime*.mjs` → 17 passed. `node --test
tests/js/personal-os-n8n-retention.test.cjs` → 1 passed against installed 2.37.7.
Ruff check/format, Mypy source (167) and runtime script (1), git diff --check pass.
No Phase35 live gates repeated. Initial typing/test-import issues were fixed;
sandbox denied the first read-only status probe, then authorized read-only retry
succeeded. Git used existing automatically inferred committer identity; no Git
identity/global configuration was changed.

AI_INFERENCE: the synthetic implementation is ready for bounded local activation
review; it does not establish new real-use or reboot acceptance. RISK/OPEN_ISSUE:
retention lacks a guaranteed deletion deadline; local Work product labels do not
establish no-egress inference; pending context and approvals expire on restart;
legacy supervisor needs fresh ownership review before stop. Existing single-note,
single-writer scope remains. No Redmine duplicate task or Sources sync added.

Counts before stage 1 activation: real-note writes, production DB/config/lifecycle mutations,
secret/.env reads, model calls, business external sends, installs and push/tag=0.
Health/SQLite metadata reads only; public official-doc retrieval only. Offline
synthetic temporary writes and test stdio child were cleaned; prepared review
plist is intentionally retained outside the repo. All remaining activation steps
are described concretely in activation-request.json with approval=false.
