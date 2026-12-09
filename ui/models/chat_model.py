"""Model layer: talks to the TelcoNova gateway (never to an LLM directly)."""

import requests
from config.settings import CHAT_ENDPOINT, REQUEST_TIMEOUT_SECONDS


class GatewayError(Exception):
    pass


class ChatModel:
    def send(self, customer_id: str, message: str) -> str:
        try:
            r = requests.post(
                CHAT_ENDPOINT,
                json={"customer_id": customer_id, "message": message},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            r.raise_for_status()
            return r.json()["reply"]
        except (requests.RequestException, KeyError, ValueError) as e:
            raise GatewayError(str(e)) from e
