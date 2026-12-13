"""Controller: holds session state and mediates between view and model."""

import uuid

import streamlit as st

from models.chat_model import ChatModel, GatewayError
from models.customer import DEMO_CUSTOMERS, Customer
from models.message import Message


class ChatController:
    def __init__(self, model: ChatModel | None = None):
        self.model = model or ChatModel()
        st.session_state.setdefault("histories", {})
        st.session_state.setdefault(
            "chat_ids", {}
        )  # one per conversation, new after clear()

    @property
    def customers(self) -> list[Customer]:
        return DEMO_CUSTOMERS

    def history(self, customer: Customer) -> list[Message]:
        return st.session_state["histories"].setdefault(customer.id, [])

    def chat_id(self, customer: Customer) -> str:
        return st.session_state["chat_ids"].setdefault(customer.id, uuid.uuid4().hex)

    def ask(self, customer: Customer, text: str) -> None:
        hist = self.history(customer)
        hist.append(Message("user", text))
        try:
            reply = self.model.send(customer.id, text, self.chat_id(customer))
        except GatewayError as e:
            reply = f"Gateway unavailable: {e}"
        hist.append(Message("assistant", reply))

    def clear(self, customer: Customer) -> None:
        st.session_state["histories"][customer.id] = []
        st.session_state["chat_ids"].pop(customer.id, None)
