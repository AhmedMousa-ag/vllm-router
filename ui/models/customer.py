from dataclasses import dataclass


@dataclass(frozen=True)
class Customer:
    id: str
    name: str


DEMO_CUSTOMERS = [
    Customer("cust_001", "Alice Johnson"),
    Customer("cust_002", "Omar Hassan"),
    Customer("cust_003", "Mei Lin"),
]
