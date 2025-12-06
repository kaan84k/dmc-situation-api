"""
Simple webhook notifier for failures (Slack/Discord compatible JSON).
"""

import json
import traceback
import urllib.request
from typing import Any, Dict, Optional


def notify(webhook_url: str, title: str, message: str, extra: Optional[Dict[str, Any]] = None):
    payload = {
        "username": "DMC Ingestion",
        "content": f"**{title}**\n{message}",
    }
    if extra:
        payload["extra"] = extra
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
        resp.read()  # drain


def notify_exception(webhook_url: str, title: str, err: Exception, context: Optional[Dict[str, Any]] = None):
    stack = traceback.format_exc()
    msg = f"{err}\n```\n{stack}\n```"
    notify(webhook_url, title, msg, extra=context)
