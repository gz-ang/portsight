"""Map host ports to Docker containers.

Works for any engine that publishes through a host proxy (Docker Desktop,
OrbStack, Colima) because the join key is the published host port, not the
name of the process holding the socket.
"""

from __future__ import annotations

import re
from .shell import run

DOCKER = "docker"
PS_FORMAT = "\t".join(
    [
        "{{.ID}}",
        "{{.Names}}",
        "{{.Image}}",
        "{{.Ports}}",
        "{{.Status}}",
        '{{.Label "com.docker.compose.project"}}',
        '{{.Label "com.docker.compose.service"}}',
        '{{.Label "com.docker.compose.project.working_dir"}}',
    ]
)

# e.g. "0.0.0.0:3306->3306/tcp" or "[::]:8025->8025/tcp"
PUBLISHED_PORT = re.compile(r"(?P<host_ip>[\d.]+|\[[0-9a-f:]+\]):(?P<host_port>\d+)->(?P<container_port>\d+)/(?P<proto>\w+)")


def _parse_ports(ports_field: str):
    for match in PUBLISHED_PORT.finditer(ports_field):
        yield int(match.group("host_port")), {
            "container_port": int(match.group("container_port")),
            "protocol": match.group("proto"),
            "host_ip": match.group("host_ip").strip("[]"),
        }


def port_map() -> dict[int, dict]:
    """Return {host_port: container info}. Empty when docker is unavailable."""
    raw = run([DOCKER, "ps", "--no-trunc", "--format", PS_FORMAT], timeout=8)
    mapping: dict[int, dict] = {}
    for line in raw.splitlines():
        columns = line.split("\t")
        if len(columns) < 8:
            continue
        cid, names, image, ports, status, project, service, working_dir = columns[:8]
        for host_port, published in _parse_ports(ports):
            if published["protocol"] != "tcp":
                continue
            # A published port appears twice (IPv4 and IPv6). Keep the IPv4
            # binding because "0.0.0.0:3306" reads better than ":::3306".
            existing = mapping.get(host_port)
            if existing and ":" not in existing["host_ip"]:
                continue
            mapping[host_port] = {
                "container_id": cid[:12],
                "container": names,
                "image": image,
                "status": status,
                "compose_project": project or None,
                "compose_service": service or None,
                "working_dir": working_dir or None,
                **published,
            }
    return mapping
