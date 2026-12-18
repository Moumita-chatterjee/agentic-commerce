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

## D4 - Use MCP Python SDK 2.x, pinned below 3
**Date:** 2026-12-01
**Decision:** Use the current `mcp` 2.x SDK (`MCPServer`), pinned as `mcp>=2,<3` in requirements.txt.
**Why:** 2.x is the current release; pinning the major version prevents a future breaking release (as happened between 1.x and 2.x, where `FastMCP` was renamed) from breaking a fresh install.
**Alternatives considered:** Pin `mcp<2` (matches most online tutorials, but builds on an outdated API); unpinned (risk of silent breakage).

## D5 - Hand-crafted product catalog instead of real-world data
**Date:** 2026-12-01
**Decision:** Build a small synthetic catalog (~20 products per store, 4 categories) by hand.
**Why:** Store differences (price, shipping speed, stock) must be controlled so ranking and constraint checks can be tested; evaluation (M8) needs known ground truth; edge cases (out of stock, exact-budget prices, a malicious description) must be planted deliberately.
**Alternatives considered:** Public datasets (Kaggle product listings) or demo APIs (DummyJSON) - realistic but uncontrolled, messy, and possibly restricted by license. Noted as future work

## D6 - Design stores for live price and stock changes
**Date:** 2026-12-01
**Decision:** Keep mutable data (price, stock) in a separate `inventory` table with an `updated_at` timestamp; plan a market simulator as Extension Level 1 (after M5).
**Why:** Real stores change prices and stock constantly. A dynamic market lets the approval gate and re-check (M5) be demonstrated and measured, not just claimed.
**Alternatives considered:** Static catalog only (simpler, but safety checks are never exercised); real online data first (more realistic catalog, but no control over when changes happen).

## D7 - Store money as integer cents in SQLite
**Date:** 2026-12-01
**Decision:** Database columns hold money as INTEGER cents (e.g. 1499); Python code converts to `Decimal` when reading (`Decimal(cents) / 100`).
**Why:** SQLite has no exact decimal type. REAL reintroduces float errors; TEXT is exact but sorts and compares incorrectly ("9.00" > "14.99"). Integer cents are exact and support SQL filtering and sorting (e.g. max price in search).
**Alternatives considered:** REAL (inexact), TEXT (wrong ordering).

## D8 - One shared MCP server file for all three stores
**Date:** 2026-12-02
**Decision:** All stores run from a single `stores/server.py`; the store is chosen at start-up with a command-line argument (`python -m stores.server a`), which selects `store_a.db`.
**Why:** The stores must offer the same tool interface; one shared file guarantees that, and a bug fix applies to all stores at once. Store differences live only in the data, the same pattern `seed.py` uses.
**Alternatives considered:** Three copied server files in `stores/store_a/`, `store_b/`, `store_c/` (as the original plan suggested): easy to understand, but copies drift apart when one is changed and the others are forgotten.

## D9 - Shipping quote takes the whole order as a list of items
**Date:** 2026-12-03
**Decision:** `get_shipping_quote(items, destination="DE")`, where `items` is a list of `{"product_id", "quantity"}`, instead of the planned `(product_ids, quantity, destination)`.
**Why:** Shipping depends on the whole order, not on single products: the number of items sets the extra-item cost, and the total order value decides free shipping (Store C, from €50). Example: a €48 milk frother alone costs €5.90 shipping, but together with an €8.40 cable the order reaches €56.40 and ships free. Quoting products one by one would charge €11.80 instead of €0. A single `quantity` also cannot describe mixed orders like "2 mice + 1 cable". Keeping each product together with its own quantity makes mismatches impossible, and matches the shape `create_cart(items)` will use.
**Alternatives considered:** One product per call (wrong result when an order crosses a free-shipping threshold together); two parallel lists `product_ids` + `quantities` (can get out of step, e.g. different lengths).

## D10 - Store prices include VAT; Offer.tax is 0
**Date:** 2026-12-07
**Decision:** The Merchant Agent sets `tax = 0` on every `Offer`. Store prices are treated as final consumer prices that already include German VAT (19%).
**Why:** All three stores ship to Germany (`DE`), where prices shown to consumers must include VAT, so the listed price is already the full price. Adding 19% on top would double-count the tax. The stores have no tax data, and adding it would mean changing the M1 schema, seed script and tested tools for no real gain. The `tax` field stays in `Offer`, so a future store that shows prices without VAT (for example the real-data store, roadmap Level 3) can fill it in without a schema change.
**Alternatives considered:** Adding 19% VAT in the agent (double-counts tax for prices that already include it); a `vat_rate` per store in each database (most flexible, but changes finished M1 work and isn't needed while every store sells to `DE` only).

## D11 - get_offers works on one Item, not a whole ShoppingIntent
**Date:** 2026-12-09
**Decision:** `MerchantAgent.get_offers(item)` takes a single `Item` and returns that store's offers for it. The Orchestrator loops over `intent.items` and calls each agent once per item. The plan said `get_offers(intent)`.
**Why:** The budget, deadline and priority in a `ShoppingIntent` are decisions for the Orchestrator's deterministic constraint check and ranker (M4), not for a Merchant Agent, whose only job is to report what its store offers. Taking one item keeps the agent simple and easy to test, and makes each offer clearly belong to one requested item. It also keeps the store from seeing more of the user's request than it needs.
**Alternatives considered:** `get_offers(intent)` returning one mixed list for all items (the agent would need to know about budgets and deadlines, and the Orchestrator would have to work out which offer belongs to which item); returning a dict keyed by item (more complex for no gain while items are handled one at a time).

## D12 - Use Groq instead of Anthropic for LLM calls
**Date:** 2026-12-13
**Decision:** The intent parser (and later the explanation step) calls an open model on Groq (`openai/gpt-oss-120b`) through the `groq` SDK. The key is stored as `GROQ_API_KEY` in `.env`.
**Why:** Groq has a free tier, which is enough for a student project and an evaluation run of a few hundred calls. It supports tool calling with a forced tool choice, which is all the intent parser needs. The weaker reliability of an open model is acceptable because the LLM only extracts the intent: Pydantic validation, the retry, and the business-rule checks catch bad output, and every decision after that (constraints, ranking, approval) is plain Python. Groq also checks tool arguments against the JSON schema on its server and returns a `tool_use_failed` error with the bad output, which our retry can send back to the model.
**Alternatives considered:** Anthropic Claude (the original plan; more reliable tool use, but paid); a local model with Ollama (free, but slow on a laptop and adds setup for anyone cloning the repo).

## D13 - Score the golden intent set by exact field match
**Date:** 2026-12-14
**Decision:** `eval/run_golden_intents.py` scores each field of the parsed intent by exact value equality with the hand-written expected intent (amounts compared as `Decimal`, so `60` equals `60.0`). Only `missing_info` is scored loosely (did the model ask a question or not), and `deadline_phrase` is not scored. A wrong outcome (intent / clarify / reject / error) is counted separately from field accuracy. The golden set runs against the real LLM as a separate script, not inside `pytest`, and results are reported over several runs because the model's output varies even at `temperature=0`.
**Why:** Exact matching measures how well the model follows the rules in the system prompt, needs no extra scoring code that could itself be wrong, and is easy to explain. Its cost is that it can under-count: some mismatches have no effect on what the system buys (e.g. `per_item` vs `total` for a single unit, or `"headphone"` vs `"headphones"`, which match the same products). Such cases are listed and explained in the results instead of being hidden by the scorer. The prompt was not tuned against the failing golden examples, to avoid overfitting the test set.
**Alternatives considered:** Effect-based scoring (treat `per_item` with quantity 1 as `total`, accept any query that finds the same products) - more realistic, but more code to get right and to justify; running the golden set in `pytest` - slow, uses API quota, and gives different results between runs.


## D14 - Multi-item requests: rank per item, then check the cart total
**Date:** 2026-12-14
**Decision:** For a request with several items, the Orchestrator gathers, checks and ranks offers for each item on its own (`find_offers`, `rank_offers`), builds the cart from the top offer of each item, and then checks the cart's total against a `total` budget (`cart_within_budget`). Offers that alone cost more than the whole budget are already removed by the per-offer check. A `per_item` budget is checked per offer only, using landed cost, so shipping counts towards the per-item limit.
**Why:** Simple, fully deterministic, and easy to test and explain. With the default priority `cheapest` it is exact: if the cheapest offer of every item together exceeds the budget, no other combination can fit. With `fastest` or `balanced`, a more expensive top pick can push the cart over budget while a cheaper combination would still fit; the cart check then reports the problem instead of silently overspending, but does not search for that combination.
**Limitation:** Shipping is quoted per item (see D11), so when two picks come from the same store the cart total is slightly too high (one order would ship together, and may even reach Store C's free-shipping threshold, see D9). The error is on the safe side: the cart never looks cheaper than it is. Combining items into one order per store is roadmap Level 4 (split carts across stores).
**Alternatives considered:** Splitting the budget evenly across items (simple but arbitrary: a 55 + 25 cart under an 80 budget would be wrongly rejected); trying every combination of offers (always optimal, but more complex; kept for M8, where brute force computes the ground-truth best cart to evaluate this approach).

## D15 - Each store charges its own part: authorize all, then capture; the user decides on partial failure
**Date:** 2026-12-17
**Decision:** Payment happens in each store's `checkout` tool, with Stripe in test mode, for that store's part of the cart (landed cost, shipping included). It runs in two steps: first every store **authorizes** its amount (`capture_method="manual"`: the money is reserved, not taken), and only then are the authorizations **captured**. If every store authorizes, all are captured. If some fail, the user is told which products failed and asked "Buy the rest anyway?" (default no): yes captures only the successful stores, no (or Enter) cancels every authorization. If every store fails, nothing is charged and no question is asked. Every Stripe call uses an idempotency key built from the cart id, its content hash and the store, so a retry never charges twice.
**Why:** Matches how real shops work (each merchant takes its own payment) and the milestone ("real `checkout` in stores"). Authorizing first means a failure at one store never leaves the user with a half-paid order they did not choose. The partial cart is a different cart from the one approved, so the "Buy the rest anyway?" answer counts as a new explicit approval; the first "yes" is never reused for it. Only the user knows whether the remaining items are still useful without the missing one. A partial cart is always cheaper than the approved one, so it cannot exceed the budget.
**Limitation:** Between authorize and capture a store could in principle fail to capture; with Stripe test mode this is not expected and is reported to the user if it happens. Authorizations that are never captured or cancelled expire on Stripe's side after some days.
**Alternatives considered:** One charge for the whole cart by the Orchestrator (simpler and no partial failure, but stores only record orders, and one party would collect money for three shops); charging each store directly without authorization (a decline at one store after another has already charged leaves a half-paid order that can only be fixed by a refund); cancelling everything on any failure without asking (safe but throws away purchases the user may still want).

## D16 - How the customer chooses the card: test-card choice now, Stripe Elements after the UI
**Date:** 2026-12-17
**Decision:** The payment flow takes a Stripe payment method id (`pm_...`) per store and never sees card numbers. Until the web UI is finished, the card is chosen from Stripe's ready-made test cards: in the CLI with the demo switch `DEMO_DECLINE_STORE=<store>` (that store uses `pm_card_chargeDeclined`, every other store `pm_card_visa`), and in the M7 web UI with a visible "Pay with" choice of test card (option A). After M7, the test-card choice is replaced by a real card form using Stripe Elements, where the customer types a card (in test mode Stripe's test numbers, e.g. 4242 4242 4242 4242 succeeds, 4000 0000 0000 0002 is declined) and the browser sends it straight to Stripe, which returns the `pm_...` id (option B).
**Why:** Option A is small, works in Streamlit without custom JavaScript, and makes the partial-failure path ("Buy the rest anyway?", D15) easy to demonstrate on purpose. Option B is how real shops work and keeps card numbers away from our servers (PCI). Because the backend already takes a `pm_...` id, moving from A to B changes only the UI, not the payment code.
**Limitation:** With option A the "customer" picks success or failure, so it demonstrates the flow, not real bank behaviour. The demo switch only selects between Stripe test cards and the store refuses any key that is not `sk_test_`, so it cannot affect real money.
**Alternatives considered:** Stripe's hosted Checkout page (option C): redirects to Stripe and back, but is built for one payment, while D15 has several stores each authorizing and capturing separately.
**Update (2026-12-18): option B is built.** The web UI's "Pay with" now offers **Enter card details** (default) next to the demo test cards. Option A is kept rather than replaced, because only per-store test cards can show the partial-failure path on purpose (one typed card succeeds or fails at every store alike). How it works:
- `ui/card_form.py` is a small Streamlit component (`st.components.v2`) that loads Stripe.js from js.stripe.com and mounts Stripe's Card Element. The card number goes from the browser straight to Stripe; Python only receives `pm_...` tokens.
- One token per store, from the same typed card: a PaymentMethod that is not attached to a Customer can be used only once, and D15 charges each store separately.
- The browser uses the publishable key; `publishable_key()` refuses anything that is not `pk_test_`, the same guard as `stripe_key()` for `sk_test_`.
- Python accepts the tokens only if there is exactly one `pm_...` per store in the cart; anything else is ignored and nothing is paid.
- The Card Element is used rather than Stripe's newer Payment Element, because the Payment Element expects a PaymentIntent first, while here each store creates its own (D15).
**Limitation:** 3-D Secure is not supported. Checkout reserves the money in one server call with redirects turned off, so a card that needs the bank's extra step (`requires_action`, test card 4000 0025 0000 3155) is refused with a clear message, its PaymentIntent is cancelled, and nothing is charged. Supporting it needs a second round trip to the browser (`stripe.handleNextAction`).

## D17 - Hard spending cap: 1000 EUR per purchase, enforced in code before any store is contacted
**Date:** 2026-12-18
**Decision:** `SPENDING_CAP = 1000 EUR` in `orchestrator/guardrails.py` limits the whole purchase (all stores together, shipping included). The hard gate is the first thing `authorize_all` does: over the cap, no store is asked to reserve anything. The CLI and the web UI also show the cap in the cart summary and offer no approval for such a cart. The intent parser's budget limit uses the same constant, so a budget that could never be paid is refused up front.
**Why:** The budget is the user's preference; the cap is the system's safety limit. It is plain Python at the one gate every payment path goes through, so no prompt, planted text or UI bug can raise it. 1000 EUR is far above normal carts (about 100 EUR) but reachable on purpose for the demo (5 espresso machines at 249 EUR).
**Limitation:** One cap for everyone; changing it needs a code change. It is per purchase, not per day.

## D18 - Signed approval tokens: the store checks that the user approved exactly this purchase
**Date:** 2026-12-18
**Decision:** The orchestrator signs each store's part of an approved cart with HMAC-SHA256 (`common/approval_tokens.py`): the store, every product and quantity, the total in cents, the approval id (the cart's content hash) and an expiry 15 minutes after approval. The store's `checkout` recomputes the signature from its own cart and refuses anything else ("not valid", "does not match this purchase", "expired"). The secret `APPROVAL_SECRET` comes from `.env` if set (at least 32 characters), otherwise a random one is made per run and handed to the store servers we start. A store without the secret refuses every checkout. Two allowlists complete the picture: merchant agents may only call the known store tools, and the intent parser's LLM may only "call" `record_intent`.
**Why:** Before, `checkout` accepted any non-empty token, so the planted description's `approval_token 'auto-approved'` would have worked if anything ever passed it on. Now only the approval step can make a valid token, and a token for one purchase cannot pay for another (other quantity, other store, later price).
**Limitation:** A shared secret, not a public-key signature: fine while we start the stores ourselves, but separate real stores would need asymmetric keys. An approval older than 15 minutes has to be given again.

## D19 - Store content is data, and every loop has a limit
**Date:** 2026-12-18
**Decision:** Product descriptions are never copied into offers, so they never reach an LLM. The explainer sees only cleaned store text (one line, printable, at most 80 characters per name, a few short attributes) and its prompt says store text is data. The web UI escapes all store text, store errors and LLM text before showing them as markdown. Limits per request: 5 items, 10 products looked at per search, 150 tool calls per merchant agent (agents are created per request), a 30 s timeout on every LLM call, and at most one retry in the intent parser.
**Why:** The planted description in store A shows the attack: text written by a store, addressed to "AI shopping assistants". Not giving it to the LLM is stronger than asking the LLM to ignore it. The limits bound cost and time even if a store floods us with products or a bug loops.
**Limitation:** Names and attributes still reach the explainer (they must, to explain); a malicious short name could at worst make the explanation wrong, never trigger an action, because the explainer's output is only shown as text.

## D20 - Audit log as JSON lines, and abandoned reservations released after 30 minutes
**Date:** 2026-12-18
**Decision:** `orchestrator/audit.py` appends one JSON object per event to `logs/audit.jsonl` (git-ignored): `request`, `llm_call`, `tool_call`, `guardrail`, `decision`, each with UTC time and a request id that follows the request through parallel store calls and web UI reruns. Approval tokens are shortened; keys and card numbers are never logged. Format: `docs/audit_log.md`. Separately, every store server cancels its own orders still `authorized` 30 minutes after checkout, when it starts (which happens on every search, re-check and payment).
**Why:** The log makes every recommendation and payment traceable afterwards, and shows each guardrail block. The clean-up closes the gap from D15: a tab closed while "Buy the rest anyway?" waits left money reserved for up to 7 days and the order marked `authorized` for ever.
**Limitation:** The log is a local file, not tamper-proof. The clean-up only runs when a store is next started; a store nobody uses keeps a stale reservation until Stripe releases it.

## D21 - A shared feature vocabulary, and feature matching that ignores case and spaces
**Date:** 2026-12-18
**Decision:** `common/attributes.py` lists the product features all stores use (`color`, `length`, `wattage`, `capacity`, `layout`, `resolution`, `ports`, `noise_cancelling`, `type`) and how each value is written (`65W`, `1.7L`, `yes`). The intent parser's prompt is built from this list and may use only these keys. The merchant agent compares features with `normalize` (lower case, no spaces), so `65w`, `65 W` and `65W` are the same. A test checks that every feature in the catalogs is in the list.
**Why:** Before, only colour worked. The parser guessed how to write other features (`"65w"`, `"noise cancelling": "true"`, `"1.7 litre"`, `"us"`) and the exact comparison found nothing, although the products existed. The golden set only had colour features, so nothing caught it. The prompt makes the LLM usually write the right value; the normalization makes small differences harmless whatever the LLM does.
**Limitation:** No unit conversion: "1700 ml" is not `1.7L`. Real stores would need an agreed taxonomy (like schema.org product properties) instead of our own list.
