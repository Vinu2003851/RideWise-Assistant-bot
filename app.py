import streamlit as st

import agent
import tools

st.set_page_config(page_title="RideWise Assist")
st.title("RideWise Assist")
state = st.session_state


def reset():
    state.history, state.chat = [], []


with st.sidebar:
    if "session" not in state:
        role = st.radio("I am a", ["Customer", "Support agent"])
        customer_id = st.text_input("Customer ID", placeholder="CUST0001") if role == "Customer" else None
        if st.button("Start session"):
            try:
                state.session = tools.Session("customer" if role == "Customer" else "agent", customer_id)
                reset()
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    else:
        st.write(f"**{state.session.customer_id or 'Support agent'}**")
        st.button("New conversation", on_click=reset)
        if st.button("End session"):
            del state["session"]
            reset()
            st.rerun()

if "session" not in state:
    st.info("Choose a role in the sidebar to start.")
    st.stop()


def show(message):
    with st.chat_message(message["role"]):
        st.markdown(message["text"].replace("$", "\\$"))
        if message.get("trace"):
            with st.expander("How I got this"):
                for step in message["trace"]:
                    st.caption(f"{step['tool']}({step['arguments']})")
                    st.json(step["result"], expanded=False)


for item in state.chat:
    show(item)

if question := st.chat_input("Ask about bookings, charges or policies"):
    state.chat.append({"role": "user", "text": question})
    show(state.chat[-1])
    with st.spinner("Checking..."):
        reply, state.history, trace = agent.answer(state.session, state.history, question)
    state.chat.append({"role": "assistant", "text": reply, "trace": trace})
    show(state.chat[-1])
