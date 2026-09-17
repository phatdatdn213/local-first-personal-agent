# Personal OS/UX — asset, API and approval refactor, 2026-09-16

> Historical first handover. The [2026-09-17 closeout](REFACTOR_R0_R4_CLOSEOUT.md)
> supersedes its outstanding real-cache, commit/checkpoint and evidence-output prevention
> gaps. Original historical artifact recovery remains explicitly unresolved.

## FACT — implementation and acceptance evidence

Executed the supplied R0 → R4 plan on Assistant HEAD `487bea3c1beeee2f4a051b4349d9aa78fb884a8c`.
Orchestrator HEAD `5a74cf9c833b4e2dbf40ac412abf4c60efdd4c08` remains unchanged.
No commit, push, production activation/restart, .env/Keychain read, package install,
real-data test, production migration or live model inference was performed.

The initial working tree already contained the Personal OS/UX implementation,
runtime integration and 21-file cache correction. These source changes remain.
[Baseline file classification](refactor-r0-r4-evidence/baseline-files.json) and
[files changed in this execution, with hashes](refactor-r0-r4-evidence/implementation-files.json)
separate that baseline from this refactor. An evidence-output preservation exception
is disclosed below; the task cannot be represented as preserving every prior artifact.

### R0 — baseline

Fixed the stale app-version assertion and three database-free visual fixtures that
matched a literal dated entrypoint. The fixture now requires exactly one app module
script and substitutes its own synthetic entrypoint independent of release date.
Initial Python run had 3 fixture failures / 1740 passes. After targeted fixture
checks (5 passed), full baseline reached **1743 passed**. JavaScript **667 passed**;
Ruff, format, Mypy, compileall and pip integrity passed. Orchestrator initially hit
the sandbox's loopback bind restriction; the explicitly permitted run outside the
sandbox reached **534 OK**, with no inference or external request.

### R1 — one asset release

`FrontendAssets` computes one SHA-256 release fingerprint from the static paths and
bytes and rewrites literal HTML/CSS/ES-module references, including dynamic imports,
to canonical absolute URLs. Every parent and leaf shares the same release identity.
Editing a leaf requires no manual version bump or import-chain edits. Existing dated
strings in source are legacy inputs, not the served release authority.

The application captures its asset snapshot during composition. A running instance
keeps its bytes on source edits; a new instance computes a new release. Deployments
therefore need an explicitly authorized application restart; this task did not restart
production. A well-formed old release URL is rejected, rather than returning new bytes
under an immutable old identity. The dashboard remains `no-store`, successful exact
release assets remain immutable, and unversioned/error URLs revalidate. CSP, static
path allowlist, symlink and traversal boundaries are retained.

Tests cover leaf-only invalidation, stable old snapshot, old-release rejection,
duplicate version queries, HEAD, missing dependencies and symlinks. The served graph
checks one URL per module, auth/capabilities state and dynamic imports. Browser cache
injection offers historical JS for legacy dated URLs: the new graph requests none.
**138 JS module URLs**, all versioned, **0 stale-cache hits**, **0 JS errors**.
The earlier before-fix cache reproduction remains described in
[todo-preview-cache-20260916.md](todo-preview-cache-20260916.md); this execution checks
the current candidate against stale-cache injection rather than re-running that old
buggy checkout. [Full dependency graph](refactor-r0-r4-evidence/asset-graph.json).

### R2 — explicit router composition

Extracted read resources, Todo and Calendar into router factories. Shared HTTP DTOs
live in `api_models.py`; compatibility exports remain in `api.py`. Todo's public
OpenAPI component name is explicitly preserved. Application lifecycle, middleware,
authentication and service construction remain in `create_app`; routers receive
explicit dependencies and retain validation/projection only. No domain service,
provider, schema or permission expansion was introduced.

Targeted API/access/proxy/Todo/Calendar/mobile contracts: **77 passed**.
The complete generated OpenAPI paths and components are **identical before/after**:
[comparison](refactor-r0-r4-evidence/r2-openapi.log).
The extraction was performed as one mechanical batch followed by the combined
per-domain/security gate, rather than making a separate checkpoint after each router.

### R3 — approval ownership

`ApprovalDispatch` is a narrow cross-domain coordinator; existing Secretary service
only stages proposals and deliberately does not own approve/reject. Domain validators,
receipt transitions, expiry, locks and canonical writes remain in their existing services.

Preserved precedence:

1. Context, then Knowledge (including Personal OS).
2. When Secretary is enabled: Inbox, Todo, then owned Project session.
3. WORK profile: Inbox, Calendar, Activity, Todo, then Project fallback.
4. TODO profile: Todo fallback.
5. Remaining local action: existing leased Agent session.

List selects by session; approve/reject use the existing action-owner predicates,
with Project session ownership as before. Selecting a domain is not authorization:
that domain still validates session, exact action and lifecycle. There is one decision
path for approve/reject, no catch-and-fallback, retry, transaction or write-order change.
HTTP errors, including Personal OS error presentation, stay in the interface.

Added **34 characterization cases before moving dispatch** (combined with asset tests:
37 passed), then ran **130 targeted tests** covering dispatch/domain/API semantics.
Existing Personal OS/remote domain tests cover rejected/expired/claimed/applied/
needs-review, concurrent approval, partial failure, invalid profile/session,
approve-once and replay. The characterization fake was subsequently typed with the
concrete async Knowledge spec to preserve its asynchronous boundary.

### R4 — terminal verification

Commands are run from Assistant unless another directory is named. All stores are
synthetic and temporary. Logs are linked under [evidence](refactor-r0-r4-evidence/).

| Command | Terminal result |
| --- | --- |
| `PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q` | **1780 passed**, one existing Starlette/httpx deprecation warning |
| `node --test tests/js/*.test.mjs` | **667 passed**, 0 failed |
| `.venv/bin/ruff check src tests` | PASS |
| `.venv/bin/ruff format --check src tests` | 315 files formatted |
| `.venv/bin/mypy` | 176 source files, no issues |
| `.venv/bin/python -m compileall -q src tests` | PASS |
| `.venv/bin/python -m pip check` | No broken requirements; cache-permission warning only |
| Orchestrator: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src ./.venv/bin/python -m unittest discover -s tests -q` | **534 OK**; existing unclosed SQLite ResourceWarning |
| Root: Assistant interpreter `-m unittest discover -s tests -q` | **31 OK** |
| `node tests/fixtures/refactor-r0-r4-browser.cjs` | PASS: **117 layout cells, 97 screenshots, 9 keyboard checks** |
| `node tests/fixtures/refactor-negative-browser.cjs` | PASS: lost response, expired session, offline navigation |
| `node tests/fixtures/refactor-negative-browser.cjs --offline-only` | PASS, no business POST |
| `git diff --check` | PASS |
| `PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q tests/test_personal_os_handover.py` after docs | **21 passed** |

Positive browser journeys: Personal OS source → local context → submitted result →
exact diff → explicit approval → status/readback; Calendar create/delete; Todo
create/complete. Every preview is observed before the explicit approval click.
Canonical final list/status is checked. Desktop 1440, mobile 390 and reflow 720 widths,
three themes, no horizontal overflow; measured controls meet the existing contrast gate.
Selected desktop/mobile diff, destructive Calendar and terminal Todo screenshots were
also inspected visually.

Negative browser journeys: response is dropped **after** the backend accepts one Todo
proposal; the UI reports uncertainty, no chat/approve/retry occurs, canonical Todo stays
active. A controlled GET 404 clears the expired approval session. Offline navigation
shows offline state without mutation. Domain expiry itself is covered by Python tests;
the browser expiry probe injects its HTTP error at the transport boundary.

Browser execution ledger (includes failed fixtures):

| Run | POSTs | Explicit synthetic approvals / canonical mutations | Result |
| --- | ---: | ---: | --- |
| First positive run | 5 | 1 Personal OS | FAIL: fixture expected trigger focus after a captured business source |
| Final positive run, two profiles | 14 | 5: Personal OS 1, Calendar 2, Todo 2 | PASS |
| First negative run | 3 | 1 Todo create | Two scenarios passed; FAIL: Projects tab hidden in mobile navigation |
| Offline-only | 0 | 0 | PASS |
| Final negative run, new store/IDs | 3 | 1 Todo create | PASS |
| Total | **25** | **8** | Six temporary server/store instances cleaned up |

The failed keyboard fixture was reset before its independent rendering matrix. The
hidden mobile navigation probe was changed to a visible Inbox tab. Failures were in
fixture assumptions; no production code was changed to make them pass. No uncertain
action ID was retried; final tests used new isolated stores. **Live inference 0,
production business writes 0, production restarts 0, external/model calls 0**.
Offline unit-suite writes are not included in the browser count. Independent final
`lsof` verification found zero listeners on the owned 8779/8783 ports; all fixture
`finally` blocks confirmed temporary directories removed.

## Evidence-output incident — FACT / OPEN_ISSUE

A harness path replacement initially failed to replace the full output path. The first
and final positive runs wrote into the existing `ux-refactor-evidence/` directory,
overwriting `result.json` and screenshot filenames shared with the old UX qualification.
The final 97 screenshots and JSON were copied into `refactor-r0-r4-evidence/`; both new
harnesses now write there. **The historical original artifact bytes were not backed up
and have not been restored.** The old narrative review remains historical, but the
colliding files in its evidence directory must not be presented as original artifacts.
[Exact collision manifest](refactor-r0-r4-evidence/evidence-output-incident.json).
No application/runtime data or source file was affected by this collision.

## AI_INFERENCE / RISK / OPEN_ISSUE

AI_INFERENCE: terminal tests support the intended offline/API/browser refactor behavior
and unchanged authorization within the checked scope. They do not prove every possible
runtime or in-flight old-tab deployment behavior.

RISK: tabs already holding legacy modules still need reload; after a future authorized
restart, an old release's lazy import may fail closed until reload. Frontend source edits
no longer hot-activate within a running snapshot. Production activation and real user
acceptance remain separate and **CHƯA ĐẠT for this candidate**. Historical UX evidence
restoration remains open because of the output collision described above.

No commits were created: this task authorized implementation/tests, but did not give
unambiguous permission to commit the large pre-existing working tree. Review grouping:
R0 baseline + fixture fixes; R1 asset release; R2 DTO/resource/Todo/Calendar routers;
R3 approval dispatch; R4 docs/evidence. `api.py` and `tests/test_api.py` span groups and
require hunk-aware staging; do not commit the whole working tree as one change or push.
Root `docs/ARCHITECTURE.md`, `docs/MODULES.md`, `docs/FLOWS.md` are updated separately
because the workspace root has no Git repository.
