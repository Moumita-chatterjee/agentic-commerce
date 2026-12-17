"""Web UI (M7): the full shopping flow in the browser.  Run from the project root:  streamlit run ui/app.py"""

import streamlit as st

st.set_page_config(page_title="Agentic Commerce", page_icon="🛒")
st.title("🛒 Agentic Commerce")
st.caption("Tell me what you need. I compare three stores, you approve, then I pay (Stripe test mode).")

if "messages" not in st.session_state:
    st.session_state.messages = []                   # the chat so far, as (role, text)

for role, text in st.session_state.messages:         # redraw the whole chat on every rerun
    with st.chat_message(role):
        st.write(text)

request = st.chat_input("e.g. two white mice and a keyboard under 120 euros total")
if request:
    st.session_state.messages.append(("user", request))
    st.session_state.messages.append(("assistant", f"You asked for: {request}"))
    st.rerun()
