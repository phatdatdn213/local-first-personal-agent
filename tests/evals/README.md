# Offline contract evaluation

This directory contains a small, deterministic Phase 2 evaluation baseline.
It exercises the real agent loop with scripted model responses and recording
tools, while keeping all state under pytest's temporary directory.

The baseline covers:

- local data is not sent to a remote model;
- a conversation cannot change its fixed session mode;
- local writes pause for approval and approval is single-use;
- public research exposes and runs only public tools;
- required and forbidden answer facts are checked as literal, case-insensitive
  sentinels.

The suite deliberately does **not** call Ollama, the network, subprocesses, MCP,
or real user data. `Settings(_env_file=None)` prevents `.env` loading, and an
autouse tripwire fails the test if a network or subprocess entry point is used.

Run only this baseline:

```bash
cd /private/tmp
PYTHONDONTWRITEBYTECODE=1 \
PYTHONPATH=/absolute/path/to/tro-li-ca-nhan \
  /absolute/path/to/tro-li-ca-nhan/.venv/bin/python \
  -m pytest -q -p no:cacheprovider \
  /absolute/path/to/tro-li-ca-nhan/tests/evals
```

## Interpretation

Passing means the tested orchestration and safety contracts still hold for the
scripted cases. It does not measure real Ollama answer quality, factual
correctness, latency, or non-deterministic model behavior. Those require a
separate, explicitly enabled live evaluation with synthetic/public inputs.
