"""Web UI (M7): the full shopping flow in the browser.  Run from the project root:  streamlit run ui/app.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # project root: Streamlit only adds ui/

import streamlit as st

from orchestrator.intent_parser import IntentParseError, IntentRejected, NeedsClarification, parse_intent


def bullet_list(lines):
    return "\n".join(f"- {line}" for line in lines)


def item_label(item):
    """e.g. "2 x mouse (color: white)"."""
    details = ", ".join(f"{key}: {value}" for key, value in item.attributes.items())
    return f"{item.quantity} x {item.query}" + (f" ({details})" if details else "")


def reply_to(text):
    """The assistant's answer to one request, and whether it was a question (so the next message adds to it)."""
    try:
        intent = parse_intent(text)
    except NeedsClarification as error:
        return "I need a bit more information:\n" + bullet_list(error.questions), True
    except IntentRejected as error:
        return "I can't do that:\n" + bullet_list(error.problems), False
    except IntentParseError:
        return "Sorry, I couldn't understand that. Please rephrase your request.", False
    items = ", ".join(item_label(item) for item in intent.items)
    budget = f" Budget {intent.budget.amount} EUR {intent.budget.scope.replace('_', ' ')}." if intent.budget else ""
    return f"Understood: {items}.{budget}", False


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
    text = f"{st.session_state.pending}. {request}" if st.session_state.pending else request
    with st.spinner("Understanding your request..."):
        answer, asked = reply_to(text)
    st.session_state.pending = text if asked else None
    st.session_state.messages.append(("assistant", answer))
    st.rerun()
