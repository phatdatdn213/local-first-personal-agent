# R0–R4 closeout — 2026-09-17

## Production follow-up — 2026-09-17

User subsequently authorized activation and commits. The seven qualified commits
were promoted intact to `main` (`3be61d6`) after full tree equality verification.
Main dashboard production activation and read-only smoke PASS; see
[handover](HANDOVER.md#main-production-activation--2026-09-17) and
[terminal evidence](qualification-runs/production-20260917/activation.json).
Dedicated Personal OS backup permission was subsequently granted; encrypted backup,
identity-checked stop/start and terminal read-only activation PASS. See
[Personal OS activation evidence](qualification-runs/personal-os-production-20260917/activation.json).
The following records the preceding offline closeout; its no-activation/dirty-main
statements describe that earlier point in time. No push occurred.

## FACT — offline closeout result

The technical/offline acceptance criteria of the supplied plan now have terminal evidence,
including a real browser-cache transition and independently tested local commits.
Production activation is separate and was not performed. The historical evidence-loss
exception is retained below; fresh evidence is not represented as restoration.

Review branch: **`refactor/personal-os-r0-r4`**. The original canonical worktree and its
branch were not reset, switched or overwritten. The review worktree is
`/private/tmp/personal-os-r0-r4-closeout/review/tro-li-ca-nhan`. No push occurred.
Production source files in the review branch and canonical worktree match byte-for-byte.

| Plan step | Review commit | Acceptance |
| --- | --- | --- |
| R0 | `a9bbc36` | Pre-existing Personal OS/UX/cache source preserved; dated fixture assertion repaired; reconstructed checkpoint 92 targeted passes; prior full baseline 1743 passes retained as historical evidence |
| R1 | `73335a2` | Content-addressed graph, auth/capabilities identity, stale-release denial and complete OpenAPI contract; 42 checkpoint passes; real cache gate below |
| R2 read resources | `852dfbd` | 56 API/security/contract passes before Todo extraction |
| R2 Todo | `b4c94ea` | 64 passes before Calendar extraction |
| R2 Calendar | `d99f94a` | 78 passes before approval extraction |
| R3 | `d7479cb` | 34 characterization tests passed before moving dispatch; 131 targeted passes afterward, preserving ownership, errors and receipt semantics |
| R4 | Tip commit, `refactor/personal-os-r0-r4` | Isolated evidence output, fresh positive/negative browser gates, full offline gates, documentation and handover |

Commits have distinct scopes and each route checkpoint retains the original public
OpenAPI paths, methods, parameters, request/response schemas and component names.
`tests/test_api_refactor_contract.py` now retains this comparison in the repository,
instead of relying only on a one-off temporary comparison. To inspect or revert, use
the dedicated review worktree and individual commits, reverting dependent later steps first. Do not reset the canonical dirty
worktree. Root architecture/module/flow/testing documents are outside either Git repository;
their final hashes are recorded separately in the closeout manifest.

## R1 real-cache acceptance

[Browser result](qualification-runs/asset-release-cnJoNr/result.json): same Chromium
context, HTTP cache enabled, **no request routing or cache-response injection**.

1. Load synthetic release A: 160 static responses, no cache hits.
2. Navigate away and reload A: **160 actual Chromium cache hits**.
3. Change only the state-owning `access-capabilities.js` leaf in temporary storage,
   then switch the fixture's release. No parent source/import edits.
4. Load B while A remains cached: **160 responses using B's fingerprint**, no A reuse.
   The state probe loads once; dynamic reads of capability/auth state see the app's state.
5. Create one synthetic Todo explicitly, then click Complete: **one proposal**, no chat,
   no automatic completion approval, and canonical Todo remains active before approval.

The first attempt measured only disk-cache and failed its cache-hit assertion before
any business POST. Chromium was using memory-cache. The terminal run records both CDP
`requestServedFromCache` and `fromDiskCache`; it uses a new isolated fixture. Failure
artifacts remain in `qualification-runs/asset-release-ZERGPg/`.

## R4 current evidence

[Accepted runs and source-binding verification](qualification-runs/closeout-y_tpqqju/accepted-runs.json)
confirm every accepted browser run matches current production source hashes.

| Gate | Exact command | Result |
| --- | --- | --- |
| Python | `PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q` | **1781 passed** |
| JavaScript | `node --test tests/js/*.test.mjs` | **668 passed** |
| Lint | `.venv/bin/ruff check src tests` | PASS |
| Format | `.venv/bin/ruff format --check src tests` | 316 files formatted |
| Types | `.venv/bin/mypy` | 176 files, no issues |
| Compile | `.venv/bin/python -m compileall -q src tests` | PASS |
| Dependencies | `.venv/bin/python -m pip check` | No broken requirements |
| Orchestrator | `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -q` | **534 OK** |
| Root | `PYTHONDONTWRITEBYTECODE=1 tro-li-ca-nhan/.venv/bin/python -m unittest discover -s tests -q` | **31 OK** |
| Real cache | `node tests/fixtures/asset-release-browser.cjs` | PASS |
| Positive/visual | `node tests/fixtures/refactor-r0-r4-browser.cjs` | **117 layout cells, 97 screenshots, 9 keyboard checks**, PASS |
| Negative | `node tests/fixtures/refactor-negative-browser.cjs` | Lost response, expired session and offline navigation: PASS |

[Full logs and checkpoint commands](qualification-runs/closeout-y_tpqqju/) retain terminal
counts. Existing warnings: Starlette/httpx deprecation, Orchestrator SQLite ResourceWarning,
and pip cache permission warning. No dependency was installed to suppress them. Final review-worktree checks after copying
the R4 artifacts passed 22 Python contract/handover tests, the evidence-collision Node
test, Ruff/format and `git diff --check`; final source/tests match the full-tested tree.

[Positive browser evidence](qualification-runs/r4-positive-nSn29G/result.json) covers
Personal OS read → context → result → exact diff → explicit approval → canonical readback;
Todo create/complete and Calendar create/delete. Desktop/mobile/reflow, three themes,
contrast and focus checks passed. Mobile diff/delete screenshots were inspected.
[Negative evidence](qualification-runs/r4-negative-PrGuFG/negative-result.json) proves no
retry/approve/chat after a proposal response is lost, session reset on approval GET 404,
and explicit offline state. Real receipt expiry/replay/claimed/needs-review semantics
remain covered by the domain/API tests; browser expiry injects the transport 404.

Continuation browser counts, including failed attempts: **20 business/read-search POSTs,
1 fixture-only release-switch POST, 7 explicit synthetic approvals/canonical mutations**.
Five temporary server/store instances were removed. Final independent `lsof` check found
**0 listeners** on owned ports 8779/8783/8784. Unit-suite synthetic writes are not included
in those browser counts. No old uncertain action ID was retried.

**Production writes/restarts/migrations 0; live inference 0; model/Cloud/external send 0;
.env/Keychain reads 0; package installs 0; pushes 0.**

## Evidence preservation and remaining historical exception

All three UX/R4 browser harnesses now allocate an exclusive, unique run directory before
starting a browser/server. An explicit `--output-dir` must not exist. The shared helper
records source hashes; its regression test proves an existing directory/result cannot
be overwritten. Default runs never target either old evidence folder.

The pre-continuation source/tests/evidence were backed up locally before edits. Audit
against the surviving original manifest found **82 exact matches and 44 mismatches**.
No byte-exact originals for the 44 mismatches were found in the related synthetic evidence
folders or prior temporary browser review. [Audit](qualification-runs/closeout-y_tpqqju/historical-audit.json).
They have **not** been restored. The fresh gates supersede current acceptance evidence;
they cannot undo the earlier preservation violation. Historical narrative and surviving
artifacts remain unchanged, with provenance notices. Do not describe the overwritten
artifacts as original or the old incident as fully recovered.

## AI_INFERENCE / RISK / OPEN_ISSUE

AI_INFERENCE: current terminal evidence supports R0–R4 implementation, API compatibility,
cache consistency and the specified synthetic journeys. The independent commit checkpoints
also close the earlier gap in per-router review/test sequencing.

RISK: deployment requires a separately approved restart to instantiate the new frontend
snapshot. Existing tabs need reload, and an old lazy-import URL can fail closed after a
release switch. This is not production activation or real-use acceptance.

OPEN_ISSUE: exact restoration of 44 historical artifacts needs an original backup not
found in the checked synthetic locations. This remains an explicit historical exception,
not a reason to relabel new evidence as old or to leave current technical acceptance vague.
