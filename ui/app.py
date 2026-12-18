"""Web UI (M7): the full shopping flow in the browser.  Run from the project root:  streamlit run ui/app.py"""

import asyncio
import os
import signal
import sys
import threading
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # project root: Streamlit only adds ui/

import streamlit as st

from agents.merchant_agent import create_agents
from common.labels import markdown_safe, offer_label as plain_offer_label
from orchestrator.approval import approval_blockers, approve, recheck_cart
from orchestrator.audit import audit, new_request, use_request
from orchestrator.constraints import cart_within_budget
from orchestrator.explainer import explain_top_offers
from orchestrator.guardrails import spending_cap_problem
from orchestrator.intent_parser import IntentParseError, IntentRejected, NeedsClarification, parse_intent
from orchestrator.orchestrator import build_cart, explain_no_offers, find_offers
from orchestrator.payment import authorize_all, cancel_all, capture_all
from ui.card_form import card_form

TOP_N = 3                 # how many offers to show per item (same as the CLI)
CARDS = {"Visa (succeeds)": "pm_card_visa",                 # Stripe test cards (D16, option A)
         "Declined card (always fails)": "pm_card_chargeDeclined"}
PAY_WITH = ["Enter card details", "Demo test cards per store"]
TEST_CARDS_HELP = ("Stripe test mode: 4242 4242 4242 4242 succeeds, 4000 0000 0000 0002 is declined, "
                   "4000 0025 0000 3155 needs 3-D Secure. Any future date, any CVC.")
STORE_COLORS = {"a": "violet", "b": "blue", "c": "orange"}   # one colour per store, used everywhere


def offer_label(offer):
    """The product label, with store-written text escaped so it shows as plain text (M6)."""
    return markdown_safe(plain_offer_label(offer))


def color(name, text):
    """Streamlit coloured text. Square brackets inside would end the markup early, so they become ( )."""
    return f":{name}[{str(text).replace('[', '(').replace(']', ')')}]"


def store_badge(store):
    """A coloured pill for a store, the same colour in every table and message."""
    return f":{STORE_COLORS.get(store, 'gray')}-badge[Store {store.upper()}]"


def bullet_list(lines):
    return "\n".join(f"- {line}" for line in lines)


def item_label(item):
    """e.g. "2 x mouse (color: white)"."""
    details = ", ".join(f"{key}: {value}" for key, value in item.attributes.items())
    return markdown_safe(f"{item.quantity} x {item.query}" + (f" ({details})" if details else ""))


def reply_to(text):
    """The assistant's answer to one request, whether it was a question (so the next message adds to it),
    and the parsed intent when there is something to search (else None)."""
    try:
        intent = parse_intent(text)
    except NeedsClarification as error:
        return "I need a bit more information:\n" + bullet_list(error.questions), True, None
    except IntentRejected as error:
        return "I can't do that:\n" + bullet_list(error.problems), False, None
    except IntentParseError:
        return "Sorry, I couldn't understand that. Please rephrase your request.", False, None
    items = ", ".join(item_label(item) for item in intent.items)
    budget = f" Budget {intent.budget.amount} EUR {intent.budget.scope.replace('_', ' ')}." if intent.budget else ""
    return f"Understood: {items}.{budget}", False, intent


def offers_table(offers):
    """The top offers of one item as a markdown table."""
    lines = ["| # | Product | Store | Price | Shipping | Total | Arrives |",
             "|---|---|---|---|---|---|---|"]
    for rank, offer in enumerate(offers, start=1):
        best = " :green-badge[Best pick]" if rank == 1 else ""
        lines.append(f"| {rank} | {offer_label(offer)}{best} | {store_badge(offer.store)} | "
                     f"{offer.unit_price} x {offer.quantity} | {offer.shipping} | "
                     f"**{offer.landed_cost}** | {offer.delivery_date} |")
    return "\n".join(lines)


def search_answer(intent):
    """Ask the three stores; return the answer text, and the results (kept for the cart in step 4)."""
    results = asyncio.run(find_offers(intent, create_agents()))
    parts = []
    for result in results:
        parts.append(f"**{item_label(result.item)}**")
        if not result.valid:
            parts.append(markdown_safe(explain_no_offers(result)))
            continue
        top = result.valid[:TOP_N]
        parts.append(offers_table(top))
        explanation = explain_top_offers(result.item, top, intent.priority)
        if explanation:
            parts.append(f"> 💡 {markdown_safe(explanation)}")          # LLM text: never inside colour markup
    return "\n\n".join(parts), results


def cart_summary(cart, budget):
    """The cart as markdown: one row per offer, the total and the total-budget check."""
    lines = ["**Your cart**", "",
             "| Product | Store | Total | Arrives |", "|---|---|---|---|"]
    for offer in cart.offers:
        lines.append(f"| {offer_label(offer)} | {store_badge(offer.store)} | {offer.landed_cost} | {offer.delivery_date} |")
    lines += ["", f"**Total: {cart.total} EUR**"]
    cap = spending_cap_problem(cart.total)
    if cap:
        lines += ["", color("red", f"✗ {cap} This cart can't be approved.")]     # blank line: its own paragraph
    if budget is not None and budget.scope != "per_item":
        if cart_within_budget(cart.offers, budget):
            lines += ["", color("green", f"✓ within your {budget.amount} EUR total budget")]
        else:
            lines += ["", color("red", f"✗ over your {budget.amount} EUR total budget by "
                                       f"{cart.total - budget.amount} EUR. This cart can't be approved.")]
    return "\n".join(lines)


def reserved_total(reserved):
    return sum((offer.landed_cost for offer, _ in reserved), Decimal("0"))


def confirmation(reserved):
    """Capture every reservation, then the final message: what was paid, the total and each order id."""
    results = asyncio.run(capture_all(reserved, create_agents()))
    paid = [(offer, reply) for offer, reply in results if "error" not in reply]
    not_paid = [(offer, reply["error"]) for offer, reply in results if "error" in reply]
    if not paid:
        return (["### " + color("red", "❌ Payment failed")]
                + [color("red", f"✗ {offer_label(offer)}: {markdown_safe(error)}") for offer, error in not_paid]
                + ["Nothing was charged."])
    total_paid = sum((Decimal(reply["total"]) for _, reply in paid), Decimal("0"))   # what the stores charged
    rows = "\n".join(f"| {offer_label(offer)} | {store_badge(offer.store)} | {markdown_safe(reply['total'])} EUR "
                     f"| `{str(reply['order_id']).replace('`', '')}` |"
                     for offer, reply in paid)
    heading = color("green", "✅ Order complete") if not not_paid else color("orange", "⚠️ Order partly complete")
    lines = ["### " + heading,
             "| Product | Store | Paid | Order ID |\n|---|---|---|---|\n" + rows,
             f"**Total paid: {total_paid} EUR**"]
    lines += [color("red", f"✗ {offer_label(offer)}: {markdown_safe(error)} (not charged)") for offer, error in not_paid]
    return lines


def pay(cart, approval, payment_methods):
    """Re-check, reserve, then capture (D15); draws nothing while it works.
    Returns the lines to show, and the reservations waiting for the user's answer (None if nothing waits)."""
    agents = create_agents()
    problems = asyncio.run(recheck_cart(cart, approval, agents))
    if problems:
        return (["### " + color("red", "⛔ Payment blocked")] + [color("red", f"✗ {markdown_safe(problem)}") for problem in problems]
                + ["Nothing was charged. Please search again."], None)
    lines = [color("green", "✓ Nothing changed since you approved.")]
    reserved, failed = asyncio.run(authorize_all(cart, approval, agents, payment_methods))
    lines += [f"{color('green', f'✓ {offer_label(offer)}')} {store_badge(offer.store)} "
              f"{color('green', f'{offer.landed_cost} EUR reserved')}" for offer, _ in reserved]
    lines += [f"{color('red', f'✗ {offer_label(offer)}')} {store_badge(offer.store)} {color('red', markdown_safe(reason))}"
              for offer, reason in failed]
    if not reserved:
        return lines + ["### " + color("red", "❌ Payment failed"), "Nothing was charged."], None
    if failed:                                    # some failed: the user decides (D15)
        question = "**" + color("orange", f"Not every store could be paid. "
                                          f"Buy the rest anyway for {reserved_total(reserved)} EUR?") + "**"
        return lines + [question], reserved
    return lines + confirmation(reserved), None


BANNER = """
<div style="background: linear-gradient(135deg, #0D9488 0%, #2563EB 100%);
            border-radius: 18px; padding: 26px 30px; color: white; margin-bottom: 14px;">
  <div style="font-size: 2.1rem; font-weight: 800;">🛒 Agentic Commerce</div>
  <div style="font-size: 1.05rem; opacity: 0.92; margin-top: 6px;">
    Tell me what you need. I compare three stores, explain the best pick,
    and pay only after you approve.</div>
  <span style="display: inline-block; margin-top: 14px; padding: 4px 12px; border-radius: 999px;
               background: rgba(255, 255, 255, 0.2); font-size: 0.85rem;">
    🧪 Stripe test mode: no real money</span>
</div>
"""
STEPS = [("🔎", "Search", "3 stores at once"), ("⚖️", "Compare", "price, shipping, delivery"),
         ("✅", "Approve", "nothing is bought before you say yes"), ("💳", "Pay", "each store charges its own part")]
EXAMPLES = ["two white mice and a keyboard under 120 euros total",
            "a mouse and a keyboard, balance price and delivery speed",
            "a kettle, as fast as possible"]

st.set_page_config(page_title="Agentic Commerce", page_icon="🛒", initial_sidebar_state="expanded")
st.markdown(BANNER, unsafe_allow_html=True)       # our own fixed text only, never user or store text

use_request(st.session_state.get("request_id"))     # every rerun continues the same request in the audit log

if "messages" not in st.session_state:
    st.session_state.messages = []                   # the chat so far, as (role, text)
if "pending" not in st.session_state:
    st.session_state.pending = None                  # a request still waiting for the user's answer
if "stage" not in st.session_state:
    st.session_state.stage = None                    # None, "cart" (waiting for approval) or "approved" (choose card, pay) or "partial"

if st.session_state.get("exited"):                   # after Exit: say goodbye, then stop the local server
    st.success("Goodbye! The app has stopped. You can close this tab.", icon="👋")
    threading.Timer(1.0, os.kill, args=(os.getpid(), signal.SIGTERM)).start()   # 1 s: let the page show it
    st.stop()

with st.sidebar:
    st.markdown("## How it works")
    st.markdown("1. **Ask** in your own words\n"
                "2. **Compare** three stores side by side\n"
                "3. **Approve** the cart: nothing is bought before\n"
                "4. **Pay**: each store charges its own part")
    st.markdown(":orange-badge[🧪 Stripe test mode: no real money]")
    st.markdown("**Stores**")
    st.markdown(" ".join(store_badge(store) for store in STORE_COLORS))
    st.divider()
    if st.button("Exit", icon=":material/logout:", width="stretch"):
        if st.session_state.stage == "partial":      # never leave money reserved behind (D15)
            with st.spinner("Cancelling the reservations..."):
                asyncio.run(cancel_all(st.session_state.reserved, create_agents()))
        st.session_state.exited = True
        st.rerun()

example = None
if not st.session_state.messages:                    # the welcome screen, before the first message
    for column, (icon, title, text) in zip(st.columns(4), STEPS):
        with column.container(border=True, height="stretch"):   # all four cards as tall as the tallest
            st.markdown(f"### {icon}\n**{title}**\n\n:gray[{text}]")
    st.markdown("**Try one of these:**")
    for text in EXAMPLES:
        if st.button(text, icon=":material/arrow_forward:"):
            example = text

for role, text in st.session_state.messages:         # redraw the whole chat on every rerun
    with st.chat_message(role):
        st.write(text)

if st.session_state.stage == "cart":                 # drawn only while a cart waits for approval
    approve_column, cancel_column = st.columns(2)
    if approve_column.button(f"Approve {st.session_state.cart.total} EUR", type="primary"):
        st.session_state.approval = approve(st.session_state.cart)
        st.session_state.stage = "approved"
        st.session_state.messages.append(("assistant", color("green", "✓ Approved. Next: payment.")))
        st.rerun()
    if cancel_column.button("Not now"):
        st.session_state.stage = None
        st.session_state.messages.append(("assistant", "Not approved. Nothing was bought."))
        st.rerun()

if st.session_state.stage == "approved":             # drawn only between Approve and Pay
    cart = st.session_state.cart
    stores = list(dict.fromkeys(offer.store for offer in cart.offers))   # each store once, in cart order
    method = st.radio("**Pay with**", PAY_WITH, horizontal=True)
    payment_methods = None
    if method == PAY_WITH[0]:                                       # the card form (D16, option B)
        st.caption(TEST_CARDS_HELP)
        tokens = card_form(stores, f"Pay {cart.total} EUR")
        # never trust the browser blindly: exactly one pm_ token per store in the cart
        if tokens and set(tokens) == set(stores) and all(str(t).startswith("pm_") for t in tokens.values()):
            payment_methods = tokens
    else:                                                           # the demo test cards (D16, option A)
        choices = {store: st.selectbox(f"Store {store.upper()}", list(CARDS), key=f"card_{store}")
                   for store in stores}
        if st.button(f"Pay {cart.total} EUR", type="primary"):
            payment_methods = {store: CARDS[label] for store, label in choices.items()}
    if payment_methods:                                             # either way: the same re-check, reserve, capture
        with st.spinner("Re-checking with the stores and paying..."):
            lines, waiting = pay(cart, st.session_state.approval, payment_methods)
        st.session_state.reserved = waiting
        st.session_state.stage = "partial" if waiting else None
        st.session_state.messages.append(("assistant", "\n\n".join(lines)))
        st.rerun()
    if st.button("Cancel"):
        st.session_state.stage = None
        st.session_state.messages.append(("assistant", "### :gray[Cancelled]\n\nNothing was charged."))
        st.rerun()

if st.session_state.stage == "partial":              # some stores failed: buy the rest, or cancel (D15)
    reserved = st.session_state.reserved
    buy_column, cancel_column = st.columns(2)
    if buy_column.button(f"Buy the rest for {reserved_total(reserved)} EUR", type="primary"):
        with st.spinner("Paying..."):
            lines = confirmation(reserved)
        st.session_state.stage = None
        st.session_state.messages.append(("assistant", "\n\n".join(lines)))
        st.rerun()
    if cancel_column.button("Cancel everything"):
        with st.spinner("Cancelling..."):
            asyncio.run(cancel_all(reserved, create_agents()))
        st.session_state.stage = None
        st.session_state.messages.append(("assistant", "### :gray[Cancelled]\n\nNothing was charged."))
        st.rerun()

if st.session_state.stage is None and st.session_state.messages:   # nothing waiting: safe to wipe
    if st.button("Start a new request"):
        for key in list(st.session_state):           # forget everything: chat, cart, approval, card choices
            del st.session_state[key]
        st.rerun()

request = st.chat_input("e.g. two white mice and a keyboard under 120 euros total") or example
if request:
    st.session_state.messages.append(("user", request))
    with st.chat_message("user"):                   # show it now, not only after the rerun
        st.write(request)
    if st.session_state.stage == "partial":          # no answer means no (D15): release the reservations
        with st.spinner("Cancelling the reservations..."):
            asyncio.run(cancel_all(st.session_state.reserved, create_agents()))
        note = "You didn't answer, so the reservations were cancelled. Nothing was charged."
        st.session_state.messages.append(("assistant", note))
        with st.chat_message("assistant"):
            st.write(note)
    st.session_state.stage = None                    # a new request always takes the old buttons away
    text = f"{st.session_state.pending}. {request}" if st.session_state.pending else request
    st.session_state.request_id = new_request()
    audit("request", channel="web", text=text)
    with st.spinner("Understanding your request..."):
        answer, asked, intent = reply_to(text)
    st.session_state.pending = text if asked else None
    st.session_state.messages.append(("assistant", answer))
    with st.chat_message("assistant"):
        st.write(answer)
    if intent:
        with st.spinner("Searching the stores..."):
            answer, results = search_answer(intent)
        st.session_state.intent = intent            # kept for step 4 (the budget check)
        st.session_state.results = results          # kept for step 4 (the cart)
        st.session_state.messages.append(("assistant", answer))
        cart = build_cart(results)
        if cart:
            st.session_state.cart = cart
            st.session_state.messages.append(("assistant", cart_summary(cart, intent.budget)))
            if not approval_blockers(cart, intent.budget):          # budget and spending cap; logged (M6)
                st.session_state.stage = "cart"
    st.rerun()
