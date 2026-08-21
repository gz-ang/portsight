"""Guess whether a port speaks HTTP, and probe liveness on demand.

Classification is done from port numbers and image/command names rather than by
speaking to the socket. Sending a probe payload to an unknown service is not
free: it shows up in that service's logs, and greeting-first protocols (MySQL,
SMTP, Redis) behave differently enough that sniffing them reliably is more code
than the answer is worth. The heuristic exists for one decision only — whether
offering "open in browser" makes sense.
"""

from __future__ import annotations

import socket

# Ports that are definitely not a browser destination.
NON_HTTP_PORTS = {
    22, 25, 53, 135, 445, 465, 587, 993, 995,
    1025, 1433, 1521, 2049, 3306, 5432, 5672, 6379,
    9092, 11211, 15672, 27017, 27036, 50000,
}

# Substrings in an image name or process command implying a non-HTTP service.
NON_HTTP_HINTS = (
    "mysql", "mariadb", "postgres", "redis", "valkey", "memcached",
    "mongo", "rabbitmq", "kafka", "elasticsearch-transport", "clickhouse-native",
    "sshd", "steam", "rapportd", "dbeaver",
)

PROBE_TIMEOUT_SECONDS = 0.25


def looks_http(entry: dict) -> bool:
    if entry["port"] in NON_HTTP_PORTS:
        return False

    haystack = " ".join(
        part
        for part in (
            entry.get("command"),
            (entry.get("container") or {}).get("image"),
            (entry.get("container") or {}).get("container"),
        )
        if part
    ).lower()
    return not any(hint in haystack for hint in NON_HTTP_HINTS)


def liveness(port: int) -> str:
    """TCP-connect to the port and return 'open', 'refused' or 'timeout'.

    No payload is sent, so nothing is written to the service's logs. Only run
    on demand — probing every port on a menu bar refresh is 30+ connects.
    """
    connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    connection.settimeout(PROBE_TIMEOUT_SECONDS)
    try:
        connection.connect(("127.0.0.1", port))
        return "open"
    except socket.timeout:
        return "timeout"
    except OSError:
        return "refused"
    finally:
        connection.close()
