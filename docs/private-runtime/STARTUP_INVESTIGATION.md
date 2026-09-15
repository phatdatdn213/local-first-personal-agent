# Main Assistant startup investigation — 2026-09-15

FACT: the main Assistant at port 8000 was offline, although its installed
RunAtLoad LaunchAgent had run once. Launchd reported exit code 1. Personal OS
at port 8766 was a separate healthy runtime. KeepAlive=false intentionally
prevents an automatic restart after failure.

The existing run_private_runtime handler wrote a failure state and then its
finally cleanup overwrote it without preserving the error code. The installed
LaunchAgent has no stdout/stderr file paths. Consequently the old error cannot
be recovered from those surfaces. A backup archive timestamp preceded the final
offline state by about 15 seconds; its existence alone does not establish that
verification completed. The backend has a ten-second readiness budget.

AI_INFERENCE: backend startup timeout or a boot-time dependency race are possible,
but neither is proven. Current Tailscale was Running without Serve/Funnel config;
this cannot establish Tailscale readiness at boot. No speculative timeout or
KeepAlive change was made.

The code change preserves the stable adapter failure_code and failure_phase
through cleanup. Normal shutdown state remains unchanged. Synthetic tests cover
both successful and incomplete cleanup after a backend-start failure: 13 tests
passed in tests/test_phase24_always_ready_runtime.py, one existing Starlette/httpx
warning. Ruff check/format and Mypy passed. No full suite repeated for this narrow
diagnostic change; git diff --check passed.

FACT: the user-approved diagnostic start loaded the existing .env and backup
Keychain account within the runtime, created/verified the lifecycle backup,
and reached backend/Serve online in 10.1 seconds. No secret values were shown,
.env was not edited, and no business POST or note write was sent by the agent.
Postcheck: main 8000 HTTP 200, Personal OS 8766 HTTP 200, main launchd running.
Runtime intentionally remains online. No cleanup of production data or retry.

RISK/OPEN_ISSUE: the original boot root cause remains unresolved because the
manual run did not reproduce it. Main-runtime automatic startup after reboot
is not newly qualified. The diagnostic code will preserve a future expected
adapter failure through cleanup; it cannot reconstruct the previous failure.
Unexpected exceptions outside that adapter contract remain a diagnostic limit.
KeepAlive remains false; do not equate a loaded launchd label with a live server.

Evidence: startup-investigation.json, startup-diagnostic-request.json,
startup-diagnostic-result.json and startup-postcheck.json in this directory.
The earlier Personal OS reboot acceptance applies only to its dedicated runtime.
