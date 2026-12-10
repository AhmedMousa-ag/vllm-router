"""Model layer: runs the LangGraph agent, which reaches the LLM only via the gateway."""

from agents import graph


class GatewayError(Exception):
    pass


class ChatModel:
    def send(self, customer_id: str, message: str) -> str:
        try:
            return graph.run(customer_id, message)
        except Exception as e:  # openai/httpx errors from the gateway
            raise GatewayError(str(e)) from e
