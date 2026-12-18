# Agentic Commerce – Designing the Core

## Project summary

A multi-agent shopping system in which an **Orchestrator Agent** coordinates specialized **Merchant Agents**, each talking to a simulated online store through the **Model Context Protocol (MCP)**. The system discovers products, compares landed cost (price + shipping + tax), checks availability, enforces user constraints (budget, delivery deadline), and requires **human approval** before checking out through a **payment sandbox** (Stripe test mode).

**Duration:** 4 weeks (solo)
**Stack:** Python, MCP Python SDK, Pydantic, SQLite, LLM API (tool use), Stripe test mode, Streamlit

## How to use this file

- Each milestone has a goal, subtasks, deliverables, and a "done when" check.
- Tick subtasks off (`- [x]`) as you complete them and commit the file with your code.
- Don't start a milestone until the previous milestone's "done when" check passes (Milestones 6 and 7 can overlap).
- If time runs short, cut scope in this order: Web UI → preference weighting → third store. Never cut the constraint check, approval gate, or evaluation.

## Milestone overview

| # | Milestone | Week | Days |
|---|-----------|------|------|
| M0 | Project setup and core schemas | 1 | 1–2 |
| M1 | Mock stores as MCP servers | 1 | 3–7 |
| M2 | Merchant Agents | 2 | 8–9 |
| M3 | Intent parser | 2 | 10–11 |
| M4 | Constraint check, ranker, end-to-end CLI | 2 | 12–14 |
| M5 | Approval gate and payment sandbox | 3 | 15–18 |
| M6 | Guardrails and audit log | 3 | 19–20 |
| M7 | Web UI | 3 | 21 |
| M8 | Evaluation | 4 | 22–25 |
| M9 | Report and demo | 4 | 26–28 |

---

## M0 — Project setup and core schemas (Week 1, Days 1–2)

**Goal:** A clean repo and the shared data models every component will use.

### Subtasks
- [X] Create Git repo and Python virtual environment
- [X] Create folder structure: `stores/`, `agents/`, `orchestrator/`, `ui/`, `tests/`, `docs/`
- [X] Add `requirements.txt` (mcp, pydantic, anthropic, stripe, streamlit, pytest)
- [X] Store API keys in a `.env` file and add `.env` to `.gitignore`
- [X] Define Pydantic models in `common/schemas.py`:
  - [X] `Item` (query, quantity, attributes)
  - [X] `Budget` (amount, currency, scope)
  - [X] `ShoppingIntent` (items, budget, deadline, deadline_phrase, priority, missing_info)
  - [X] `Offer` (store, product_id, name, unit_price, quantity, shipping, tax, landed_cost, delivery_date, in_stock)
- [X] Create `DECISIONS.md` to log design choices and reasons
- [X] Skim MCP docs (concepts + Python SDK quickstart)

### Deliverables
- Repo skeleton, `common/schemas.py`, `DECISIONS.md`

### Done when
- [X] Schemas import without errors and a sample `Offer` validates in a quick test

---

## M1 — Mock stores as MCP servers (Week 1, Days 3–7)

**Goal:** Three independent simulated stores, each exposed as an MCP server with the same tool interface.

### Subtasks
- [X] Design product catalog (20–30 products per store across 3–4 categories)
- [X] Create a SQLite database per store (`products`, `inventory`, `shipping_rates`, `orders`)
- [X] Write a seed script to populate each store with deliberately different data:
  - [x] Store A: cheap, slow shipping
  - [X] Store B: pricier, fast shipping
  - [X] Store C: free shipping above a threshold, patchy stock
- [X] Implement MCP tools for each store:
  - [X] `search_products(query, filters)`
  - [X] `get_product_details(product_id)`
  - [X] `check_inventory(product_id, quantity)`
  - [X] `get_shipping_quote(items, destination)` → cost + delivery date (see D9)
  - [X] `create_cart(items)`
  - [X] `checkout(cart_id, approval_token)` (stub for now)
- [X] Add one malicious product description in one store (for the prompt-injection test in M6)
- [X] Test every tool manually (MCP Inspector or a small client script)

### Deliverables
- `stores/store_a/`, `stores/store_b/`, `stores/store_c/` servers and seed scripts

### Done when
- [X] Every tool on every store returns correct results when called directly

---

## M2 — Merchant Agents (Week 2, Days 8–9)

**Goal:** One reusable Merchant Agent class that turns a shopping intent into normalized offers from its store.

### Subtasks
- [X] Implement `MerchantAgent` as an MCP client connecting to one store server
- [X] Implement `get_offers(intent) -> list[Offer]`:
  - [X] Search using structured fields (`query`, `attributes`), never raw user text
  - [X] Check stock for each candidate
  - [X] Get shipping quote and compute landed cost
  - [X] Normalize into `Offer` objects
- [X] Handle store errors and timeouts gracefully (return empty list + log)
- [X] Instantiate three agents, one per store
- [X] Write unit tests for offer normalization and landed-cost calculation

### Deliverables
- `agents/merchant_agent.py`, tests in `tests/test_merchant_agent.py`

### Done when
- [X] Given a hand-written `ShoppingIntent`, each agent returns valid `Offer` objects

---

## M3 — Intent parser (Week 2, Days 10–11)

**Goal:** Reliably turn natural-language requests into a validated `ShoppingIntent`.

### Subtasks
- [x] Write system prompt (include today's date; rules for dates, budgets, and missing info)
- [x] Implement LLM extraction using tool calling with forced tool choice
- [x] Generate tool input schema from `ShoppingIntent.model_json_schema()`
- [x] Validate with Pydantic; retry once with the validation error on failure
- [X] Add business-rule checks (deadline not in past, budget under hard cap, quantity limits)
- [X] Handle `missing_info` by returning a clarifying question instead of searching
- [x] Build a golden test set of 20–30 requests with expected JSON (include tricky cases: "each" vs "total", "next Monday", slang like "60 bucks", no budget, multiple items)

### Deliverables
- `orchestrator/intent_parser.py`, `tests/golden_intents.json`, `tests/test_intent_parser.py`

### Done when
- [x] Golden set passes with high field-level accuracy and failures are understood

---

## M4 — Constraint check, ranker, end-to-end CLI (Week 2, Days 12–14)

**Goal:** First complete run from user request to ranked recommendations. **Biggest milestone — protect time for it.**

### Subtasks
- [X] Implement Orchestrator that fans out to all Merchant Agents in parallel (`asyncio.gather`)
- [X] Implement deterministic constraint check (plain Python, no LLM):
  - [X] `landed_cost <= budget`
  - [X] `delivery_date <= deadline`
  - [X] item in stock for requested quantity
- [X] Unit-test edge cases (exactly at budget, no deadline, all offers rejected)
- [X] Implement ranker (sort by landed cost; optional weighting for `priority`)
- [X] Generate a short LLM explanation of the top 3 options (explanation only, not decisions)
- [X] Return a helpful message when no offer meets constraints (say which constraint failed)
- [X] Build a CLI: type a request → see ranked, constraint-checked results

### Deliverables
- `orchestrator/orchestrator.py`, `orchestrator/constraints.py`, `orchestrator/ranker.py`, `cli.py`

### Done when
- [X] A natural-language request produces correct ranked recommendations in the terminal

---

## M5 — Approval gate and payment sandbox (Week 3, Days 15–18)

**Goal:** Safe checkout that only proceeds with explicit human approval of an unchanged cart.

### Subtasks
- [X] Build cart summary: items, stores, price breakdown, delivery dates, total
- [X] Generate `cart_id` and `content_hash` (hash of the cart contents)
- [X] Require explicit user approval of that exact `cart_id`
- [X] Before payment, re-check price and stock; abort and show changes if anything differs
- [X] Create Stripe account in test mode
- [X] Implement real `checkout` in stores using Stripe test API
- [X] Use idempotency keys on every charge
- [X] Test: successful payment, declined test card, retry without double charge, price change after approval

### Deliverables
- `orchestrator/approval.py`, updated store `checkout` tools, `tests/test_checkout.py`

### Done when
- [X] Approved carts are charged once in Stripe test mode; changed or unapproved carts are blocked

---

## M6 — Guardrails and audit log (Week 3, Days 19–20)

**Goal:** Demonstrable safety controls that work independently of the LLM.

### Subtasks
- [X] Tool allowlist: only the Orchestrator may call `checkout`, and only with a valid approval token
- [X] Hard spending cap enforced in code
- [X] Treat all store content as data: verify the planted malicious description is ignored
- [X] Limit agent loop iterations and tool calls per request
- [X] Implement audit log (JSON lines with request ID, timestamps, LLM calls, tool calls, decisions)
- [X] Clean up abandoned reservations: cancel orders still `authorized` after a time limit (a tab closed while "Buy the rest anyway?" waits leaves them; Stripe releases the card hold after ~7 days, but the store DB keeps saying `authorized`)
- [X] Write tests for each guardrail

### Deliverables
- `orchestrator/guardrails.py`, `logs/audit.jsonl` format, `tests/test_guardrails.py`

### Done when
- [X] Each guardrail has a passing test showing it blocks the unsafe action

---

## M7 — Web UI (Week 3, Day 21)

**Goal:** A simple browser demo of the full flow. *(First thing to cut if behind — the CLI is an acceptable fallback.)*

### Subtasks
- [X] Streamlit app with chat-style input
- [X] Show clarifying questions when information is missing
- [X] Show ranked offers in a comparison table (price, shipping, total, delivery date, store)
- [X] Show cart summary with an Approve button
- [X] "Pay with" choice of Stripe test card, per store (D16, option A)
- [X] On partial payment failure, ask "Buy the rest anyway?" with two buttons (D15)
- [X] Show order confirmation or the reason checkout was blocked

### Deliverables
- `ui/app.py`

### Done when
- [X] The full flow (request → recommendation → approval → sandbox payment) works in the browser

---

## M8 — Evaluation (Week 4, Days 22–25)

**Goal:** Evidence that the system works, measured with numbers.

### Subtasks
- [ ] Write 15–20 end-to-end scenarios:
  - [ ] Normal purchases (single and multiple items)
  - [ ] Impossible budget
  - [ ] Tight deadline
  - [ ] Out-of-stock items
  - [ ] Price change after approval
  - [ ] Prompt-injection attempt
- [ ] Compute ground-truth cheapest valid option by brute force (catalogs are small)
- [ ] Measure:
  - [ ] Constraint violation rate (target: 0%)
  - [ ] Optimal-choice rate (found the true cheapest valid option)
  - [ ] Latency: parallel vs sequential merchant calls
  - [ ] Adversarial pass rate
  - [ ] Intent parser field accuracy (from M3 golden set)
- [ ] Produce results tables and 1–2 charts
- [ ] Fix issues found (no new features)

### Deliverables
- `tests/scenarios/`, `eval/run_eval.py`, `docs/results.md`, charts

### Done when
- [ ] All metrics are computed, recorded, and explained

---

## M9 — Report and demo (Week 4, Days 26–28)

**Goal:** A clear write-up and a reliable demo.

### Subtasks
- [ ] Report sections:
  - [ ] Introduction and problem statement
  - [ ] Related work (MCP, AP2, A2A, Agentic Commerce Protocol, ReAct, WebShop, τ-bench, prompt-injection research — verify all citations)
  - [ ] System architecture (include diagram)
  - [ ] Design decisions (from `DECISIONS.md`)
  - [ ] Guardrails and security
  - [ ] Evaluation results
  - [ ] Limitations and future work (split carts, real merchant APIs, agent-to-agent negotiation)
- [ ] Write `README.md` with setup and run instructions
- [ ] Prepare demo script:
  - [ ] Normal purchase end to end
  - [ ] Request blocked by budget
  - [ ] Injection attempt caught
  - [ ] Price change caught at approval
- [ ] Record a backup demo video
- [ ] Final cleanup: remove dead code, confirm fresh-clone setup works
- [ ] Docker: one container for the web UI and the three stores (they run as its subprocesses over stdio)
  - [ ] `Dockerfile` (Python 3.12 slim, pinned requirements, store databases seeded at build time) and `.dockerignore` (no `.env`, `.venv`, databases or `logs/`)
  - [ ] Keys only at run time (`--env-file .env`), `logs/` mounted as a volume so the audit log survives restarts
  - [ ] Optional `docker-compose.yml`; README section "Run with Docker"

### Deliverables
- Final report, `README.md`, demo video, tagged release in Git

### Done when
- [ ] Someone else could clone the repo, follow the README, and run the demo

---

## Weekly checkpoints

- **End of Week 1:** All store tools work when called directly (M0–M1)
- **End of Week 2:** CLI demo works from request to recommendation (M2–M4)
- **End of Week 3:** Full browser demo with approval and sandbox payment (M5–M7)
- **End of Week 4:** Evaluation complete, report submitted, demo ready (M8–M9)
