# Personal OS — acceptance ledger and canonical handover

This file is the canonical maintained Personal OS handover in the Assistant
repository. Root PROJECT_STATUS.md and docs/PERSONAL_OS_INTEGRATION.md point here;
root has no Git repository. Private historical working papers remain local and
are not the current acceptance ledger. No duplicate ongoing status updates.

## A — Nhận và áp dụng T11 cho một note Personal OS

FACT: historical real-use acceptance on 2026-09-14 is APPLIED_VERIFIED:
ChatGPT → MCP/tunnel/n8n → local exact diff → user approve-once → canonical note
readback. Evidence: manual-chatgpt-applied-result.json. Only the existing note
20_PROJECTS/AI_AGENT/TASK_NOTES/PERSONAL_OS_CONNECTION.md, section Kết quả công việc.
2026-09-15 read-only audit confirms current note hash equals terminal evidence
and that request's receipt is still applied. This is not a fresh live execution.
Dedicated runtime: Assistant8766, n8n5686, tunnel8782; Keychain authentication,
not the main 8000/.env service. Pending UI is per authenticated browser tab.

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

## Remaining acceptance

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

Task permissions: offline implementation/tests and local reviewed commits only.
No .env/secret access, production write/lifecycle, inference, app/workflow change,
autostart install, package install, push or tag. Prepare exact approval artifacts
for those steps while completing independent authorized work.

## B–C–D update — 2026-09-15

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

Counts this task: real-note writes, production DB/config/lifecycle mutations,
secret/.env reads, model calls, business external sends, installs and push/tag=0.
Health/SQLite metadata reads only; public official-doc retrieval only. Offline
synthetic temporary writes and test stdio child were cleaned; prepared review
plist is intentionally retained outside the repo. All remaining activation steps
are described concretely in activation-request.json with approval=false.
