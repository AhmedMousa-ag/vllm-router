"""Controller: holds session state and mediates between view and model."""
import streamlit as st

from models.chat_model import ChatModel, GatewayError
from models.customer import DEMO_CUSTOMERS, Customer
from models.message import Message


class ChatController:
    def __init__(self, model: ChatModel | None = None):
        self.model = model or ChatModel()
        st.session_state.setdefault("histories", {})

    @property
    def customers(self) -> list[Customer]:
        return DEMO_CUSTOMERS

    def history(self, customer: Customer) -> list[Message]:
        return st.session_state["histories"].setdefault(customer.id, [])

    def ask(self, customer: Customer, text: str) -> None:
        hist = self.history(customer)
        hist.append(Message("user", text))
        try:
            reply = self.model.send(customer.id, text)
        except GatewayError as e:
            reply = f"⚠️ Gateway unavailable: {e}"
        hist.append(Message("assistant", reply))

    def clear(self, customer: Customer) -> None:
        st.session_state["histories"][customer.id] = []
