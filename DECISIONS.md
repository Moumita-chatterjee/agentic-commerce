# Design Decisions

## D1 - Use a virtual environment and requirements.txt
**Date:** 2026-11-30
**Decision:** Isolate dependencies in .venv; list them in requirements.txt.
**Why:** Reproducible setup; anyone can clone and install with one command.
**Alternatives considered:** Global install (risk of version conflicts), Poetry (more tooling to learn).

## D2 - Use Decimal for money
**Date:** 2026-11-30
**Decision:** Represent all monetary amounts (prices, shipping, tax, landed cost, budget) as Python `Decimal`, created from strings (e.g. `Decimal("19.99")`), never from floats.
**Why:** Budget and price checks must be exact. Floats are stored in binary and cannot represent many decimal values precisely (`0.1 + 0.2 == 0.30000000000000004`), so an order costing exactly the budget could be wrongly rejected. `Decimal` gives exact decimal arithmetic, and Pydantic validates it natively.
**Alternatives considered:**
- *float*: simple and fast, but rounding errors make budget comparisons unreliable.
- *Integer cents* (e.g. €19.99 stored as `1999`): exact and widely used (Stripe uses it), but less readable in code and logs, and easy to forget the ×100 conversion. We will convert to cents only at the Stripe boundary in M5.

## D3 - Reject unknown fields in all schemas
**Date:** 2026-11-30
**Decision:** All Pydantic models inherit from `StrictModel`, which sets `extra="forbid"`.
**Why:** By default Pydantic silently drops unknown fields. A typo from the LLM (e.g. `deadine` instead of `deadline`) would be lost without warning and the system would act on incomplete data. Failing loudly lets the intent parser retry with the error message (M3).
**Alternatives considered:** Default `extra="ignore"` (silent data loss); `extra="allow"` (accepts arbitrary, unvalidated data from LLM or stores).