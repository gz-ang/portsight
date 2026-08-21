"""Fire macOS notifications through SwiftBar's URL scheme.

Alerts are debounced through the history state: each (port, pid) is announced
once. Without that, a port bound to 0.0.0.0 would re-alert on every refresh.
"""

from __future__ import annotations

import subprocess
from urllib.parse import urlencode

PLUGIN_NAME = "portsight"


def send(title: str, body: str) -> None:
    url = "swiftbar://notify?" + urlencode(
        {"plugin": PLUGIN_NAME, "title": title, "body": body}
    )
    try:
        subprocess.run(["/usr/bin/open", url], capture_output=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


def announce(report: list[dict], state: dict) -> None:
    """Notify about newly public ports and newly conflicting ports.

    Mutates `state` so the caller can persist the debounce flags.
    """
    for entry in report:
        key = f"{entry['port']}:{entry['pid']}"
        tracked = state.get(key)
        if tracked is None:
            continue

        if entry["is_public"] and not tracked["notified_public"]:
            send(
                f"Port {entry['port']} is public",
                f"{entry['command']} is reachable from your network "
                f"(bound to {', '.join(entry['hosts'])})",
            )
            tracked["notified_public"] = True

        if entry["conflicts"] and not tracked["notified_conflict"]:
            rivals = ", ".join(conflict["label"] for conflict in entry["conflicts"])
            send(
                f"Port {entry['port']} conflict",
                f"{entry['command']} shares this port with {rivals}",
            )
            tracked["notified_conflict"] = True
