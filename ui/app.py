"""Web UI (M7): the full shopping flow in the browser.  Run from the project root:  streamlit run ui/app.py"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # project root: Streamlit only adds ui/

import streamlit as st

from agents.merchant_agent import create_agents
from common.labels import offer_label
from orchestrator.explainer import explain_top_offers
from orchestrator.intent_parser import IntentParseError, IntentRejected, NeedsClarification, parse_intent
from orchestrator.orchestrator import explain_no_offers, find_offers

TOP_N = 3                 # how many offers to show per item (same as the CLI)


def bullet_list(lines):
    return "\n".join(f"- {line}" for line in lines)


def item_label(item):
    """e.g. "2 x mouse (color: white)"."""
    details = ", ".join(f"{key}: {value}" for key, value in item.attributes.items())
    return f"{item.quantity} x {item.query}" + (f" ({details})" if details else "")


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
        lines.append(f"| {rank} | {offer_label(offer)} | {offer.store.upper()} | "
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
            parts.append(explain_no_offers(result))
            continue
        top = result.valid[:TOP_N]
        parts.append(offers_table(top))
        explanation = explain_top_offers(result.item, top, intent.priority)
        if explanation:
            parts.append(f"→ {explanation}")
    return "\n\n".join(parts), results


st.set_page_config(page_title="Agentic Commerce", page_icon="🛒")
st.title("🛒 Agentic Commerce")
st.caption("Tell me what you need. I compare three stores, you approve, then I pay (Stripe test mode).")

if "messages" not in st.session_state:
    st.session_state.messages = []                   # the chat so far, as (role, text)
if "pending" not in st.session_state:
    st.session_state.pending = None                  # a request still waiting for the user's answer

for role, text in st.session_state.messages:         # redraw the whole chat on every rerun
    with st.chat_message(role):
        st.write(text)

request = st.chat_input("e.g. two white mice and a keyboard under 120 euros total")
if request:
    st.session_state.messages.append(("user", request))
    with st.chat_message("user"):                   # show it now, not only after the rerun
        st.write(request)
    text = f"{st.session_state.pending}. {request}" if st.session_state.pending else request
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
    st.rerun()
