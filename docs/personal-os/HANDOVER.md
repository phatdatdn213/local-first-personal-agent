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
