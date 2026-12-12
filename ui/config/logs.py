"""JSON logs on stdout, one line per event, like the gateway's. Never message text or customer data."""

import json
import logging
import sys
import time

_logger = logging.getLogger("telconova.ui")
if not _logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(_handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False


def log_event(event: str, **fields) -> None:
    _logger.info(json.dumps({"ts": round(time.time(), 3), "event": event, **fields}))
