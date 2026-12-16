# LLM explanation of the top offers (M4)

`orchestrator/explainer.py` asks the LLM for 1–2 sentences on why the first offer is ranked first.
The ranking, the cart total and the budget check are done in Python before the LLM is called;
the LLM only explains them. If the call fails or returns nothing, the CLI shows no explanation.

## What the LLM is given

Only `offer_facts`: rank, name, attributes, store, total price (`total_eur`, as an exact string),
shipping and arrival date for each of the top 3 offers, plus the request and the priority.

## Observed (manual runs, 2026-12-16)

| Problem | Fix |
|---|---|
| Called a total of 32.50 EUR for two mice "32.50 each" | Prompt rule: `total_eur` is the price for the whole quantity, never per item |
| Referred to "Offer 1", which the user never sees | Prompt rule: refer to offers by product name and store |

After the fix, every price, date and shipping amount in 5 explanations (mouse, keyboard and
power bank; cheapest, fastest and balanced) matched the offers shown above them.

## Known risk

The LLM sometimes does its own arithmetic, for example "costs 5.75 EUR more than store A"
or "arrives three days sooner". Those numbers are not in the facts it was given. They were
correct in every run so far, but they are not checked by code. This is acceptable because the
explanation is informational only: every number the user approves or pays comes from Python.
A systematic check of explanations is left for M8.
