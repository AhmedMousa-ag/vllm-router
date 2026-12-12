"""Structured JSON logs and Prometheus counters for gateway decisions.

Logs never carry raw customer values: only flags, aliases, tiers and reasons.
"""

import json
import logging
import sys
import time

from prometheus_client import Counter

_logger = logging.getLogger("telconova.gateway")
if not _logger.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(_h)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False

ROUTING_DECISIONS = Counter(
    "telconova_routing_decisions_total",
    "Routing decisions taken by the gateway",
    ["client", "requested", "tier", "reason"],
)
REJECTIONS = Counter(
    "telconova_gateway_rejections_total",
    "Requests the gateway refused before any model call",
    ["client", "reason"],
)
TIER_ERRORS = Counter(
    "telconova_tier_errors_total",
    "Model calls that failed, by tier",
    ["client", "tier", "error"],
)
GUARDRAIL_DECISIONS = Counter(
    "telconova_guardrail_decisions_total",
    "Guardrail decisions: redactions, blocks and judge results",
    ["client", "stage", "type", "action"],
)


def log_event(event: str, **fields) -> None:
    _logger.info(json.dumps({"ts": round(time.time(), 3), "event": event, **fields}, default=str))
