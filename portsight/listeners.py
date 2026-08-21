"""Discover listening TCP sockets via lsof."""

from __future__ import annotations

from .shell import run

LSOF = "/usr/sbin/lsof"
# -F emits one field per line (machine readable) so command names containing
# spaces cannot corrupt column parsing.
LSOF_FIELDS = "pcftPn"


def _parse_endpoint(name: str) -> tuple[str, int] | None:
    """Split an lsof NAME like '*:8080', '127.0.0.1:3000' or '[::1]:5000'."""
    if "->" in name:  # an established connection, not a listener
        return None
    host, separator, port = name.rpartition(":")
    if not separator or not port.isdigit():
        return None
    return host.strip("[]") or "*", int(port)


def _iter_records(raw: str):
    """Yield (pid, command, name, socket_type) tuples from lsof -F output."""
    pid = command = socket_type = name = None
    for line in raw.splitlines():
        if not line:
            continue
        tag, value = line[0], line[1:]
        if tag == "p":
            # Flush the previous process's last file record before switching,
            # otherwise its socket is attributed to the incoming pid.
            if name is not None and pid is not None:
                yield pid, command, name, socket_type
            pid, command, name, socket_type = int(value), None, None, None
        elif tag == "c":
            command = value
        elif tag == "f":
            if name is not None and pid is not None:
                yield pid, command, name, socket_type
            name, socket_type = None, None
        elif tag == "t":
            socket_type = value
        elif tag == "n":
            name = value
    if name is not None and pid is not None:
        yield pid, command, name, socket_type


def collect(include_all_users: bool = False) -> list[dict]:
    """Return one entry per (port, pid), merging IPv4/IPv6 duplicates.

    Without root, lsof only reports sockets owned by the current user. Pass
    include_all_users to shell out through sudo (will prompt).
    """
    argv = [LSOF, "-nP", "-iTCP", "-sTCP:LISTEN", "-F", LSOF_FIELDS]
    if include_all_users:
        argv = ["/usr/bin/sudo", "-n"] + argv

    merged: dict[tuple[int, int], dict] = {}
    for pid, command, name, socket_type in _iter_records(run(argv)):
        endpoint = _parse_endpoint(name)
        if endpoint is None:
            continue
        host, port = endpoint
        entry = merged.setdefault(
            (port, pid),
            {
                "port": port,
                "pid": pid,
                "command": command or "?",
                "hosts": set(),
                "families": set(),
            },
        )
        entry["hosts"].add(host)
        if socket_type:
            entry["families"].add(socket_type)

    listeners = []
    for entry in merged.values():
        entry["hosts"] = sorted(entry["hosts"])
        entry["families"] = sorted(entry["families"])
        entry["is_public"] = any(h in ("*", "0.0.0.0", "::") for h in entry["hosts"])
        listeners.append(entry)
    return sorted(listeners, key=lambda e: e["port"])
