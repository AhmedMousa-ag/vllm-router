"""At the end of the run, copies the gateway's chat logs to a folder on the host and says where they are."""

import os
import shutil

_SOURCE = os.getenv("CHAT_LOG_DIR", "logs")
_REVIEW = os.getenv("REVIEW_DIR")


def pytest_sessionfinish(session, exitstatus):
    if not _REVIEW or not os.path.isdir(_SOURCE):
        return
    uid, gid = int(os.getenv("HOST_UID", "1000")), int(os.getenv("HOST_GID", "1000"))
    os.chown(_REVIEW, uid, gid)  # Docker creates a missing bind-mounted folder as root
    for name in os.listdir(_SOURCE):
        if name.endswith(".json"):
            target = shutil.copy(os.path.join(_SOURCE, name), _REVIEW)
            os.chown(target, uid, gid)


def pytest_terminal_summary(terminalreporter):
    where = os.getenv("HOST_LOG_DIR") or _REVIEW or _SOURCE
    terminalreporter.write_line(
        f"Chat logs for human review: {where}/  (one <chat id>.json per chat)",
        bold=True,
    )
