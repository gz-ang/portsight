"""Track when ports appear and disappear.

Snapshots are not stored. A full scan serialises to roughly 26 KB, which at a
60-second refresh would be ~37 MB a day for information that barely changes.
Only transitions are recorded: an appear/disappear event is about 100 bytes, and
real churn on a dev machine is tens of events a day.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

STATE_FILE = "state.json"
EVENTS_FILE = "events.jsonl"


def state_dir() -> Path:
    """SwiftBar hands each plugin its own cache directory; honour it when set."""
    provided = os.environ.get("SWIFTBAR_PLUGIN_CACHE_PATH")
    path = Path(provided) if provided else Path.home() / ".cache" / "portsight"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _key(entry: dict) -> str:
    return f"{entry['port']}:{entry['pid']}"


def _read_state(directory: Path) -> dict:
    try:
        return json.loads((directory / STATE_FILE).read_text())
    except (OSError, ValueError):
        return {}


def _append_events(directory: Path, events: list[dict], limit: int) -> None:
    if not events:
        return
    path = directory / EVENTS_FILE
    try:
        with path.open("a") as handle:
            for event in events:
                handle.write(json.dumps(event) + "\n")
        lines = path.read_text().splitlines()
        if len(lines) > limit:
            path.write_text("\n".join(lines[-limit:]) + "\n")
    except OSError:
        pass


def update(report: list[dict], limit: int = 5000) -> dict:
    """Diff this scan against the last one, log transitions, return state.

    Returns the state dict so callers can read `first_seen` timestamps. Any
    failure degrades to an empty state — history is an enhancement and must
    never be a dependency.
    """
    directory = state_dir()
    previous = _read_state(directory)
    now = time.time()

    # On the very first run everything looks new. Treat that scan as a baseline
    # and pre-mark it as announced, otherwise every public port fires a
    # notification at once.
    cold_start = not previous

    current: dict[str, dict] = {}
    events: list[dict] = []

    for entry in report:
        key = _key(entry)
        known = previous.get(key)
        current[key] = {
            "first_seen": known["first_seen"] if known else now,
            "is_public": entry["is_public"],
            "conflicted": bool(entry["conflicts"]),
            "notified_public": cold_start or bool(known and known.get("notified_public")),
            "notified_conflict": cold_start or bool(known and known.get("notified_conflict")),
        }
        if not known:
            events.append(
                {
                    "at": now,
                    "kind": "appear",
                    "port": entry["port"],
                    "pid": entry["pid"],
                    "what": entry["command"],
                    "public": entry["is_public"],
                }
            )

    for key, known in previous.items():
        if key not in current:
            port, _, pid = key.partition(":")
            events.append(
                {
                    "at": now,
                    "kind": "disappear",
                    "port": int(port),
                    "pid": int(pid),
                    "lived": round(now - known.get("first_seen", now)),
                }
            )

    _append_events(directory, events, limit)
    save(current)
    return current


def save(state: dict) -> None:
    """Persist state. Called again after notify updates its debounce flags."""
    try:
        (state_dir() / STATE_FILE).write_text(json.dumps(state))
    except OSError:
        pass


def describe_age(seconds: float) -> str:
    if seconds < 90:
        return f"{int(seconds)}s ago"
    if seconds < 5400:
        return f"{int(seconds // 60)}m ago"
    if seconds < 172800:
        return f"{int(seconds // 3600)}h ago"
    return f"{int(seconds // 86400)}d ago"


def recent_events(count: int = 10) -> list[dict]:
    try:
        lines = (state_dir() / EVENTS_FILE).read_text().splitlines()
    except OSError:
        return []
    events = []
    for line in lines[-count:]:
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    return list(reversed(events))
