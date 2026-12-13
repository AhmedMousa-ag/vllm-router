"""View: renders Streamlit widgets only; no business logic."""

import streamlit as st

from config.settings import APP_TITLE, GRAFANA_URL
from controllers.chat_controller import ChatController


def render(controller: ChatController) -> None:
    st.set_page_config(page_title=APP_TITLE, page_icon="📱")
    st.title(f"📱 {APP_TITLE}")

    with st.sidebar:
        customer = st.selectbox(
            "Who are you?", controller.customers, format_func=lambda c: c.name
        )
        if st.button("Clear chat"):
            controller.clear(customer)
        st.markdown(f"[Dashboards]({GRAFANA_URL})")

    for m in controller.history(customer):
        st.chat_message(m.role).write(m.content)

    if text := st.chat_input("Ask about your bill, balance, plans…"):
        with st.spinner("Thinking…"):
            controller.ask(customer, text)
        st.rerun()
