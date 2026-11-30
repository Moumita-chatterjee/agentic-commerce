# Design Decisions

## D1 - Use a virtual environment and requirements.txt
**Date:** 2026-11-30
**Decision:** Isolate dependencies in .venv; list them in requirements.txt.
**Why:** Reproducible setup; anyone can clone and install with one command.
**Alternatives considered:** Global install (risk of version conflicts), Poetry (more tooling to learn).
