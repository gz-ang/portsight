"""Join listeners, Docker containers and process attribution into one report."""

from __future__ import annotations

from collections import defaultdict

from . import classify, docker, listeners, processes


def _mark_conflicts(report: list[dict]) -> None:
    """Flag ports claimed by more than one process.

    This is legal (one process on IPv4, another on IPv6, or one bound to
    127.0.0.1 and another to *) but it is almost always the reason a request
    reaches the wrong service, so it deserves a warning.
    """
    by_port: dict[int, list[dict]] = defaultdict(list)
    for entry in report:
        by_port[entry["port"]].append(entry)

    for entries in by_port.values():
        if len(entries) < 2:
            continue
        for entry in entries:
            entry["conflicts"] = [
                {
                    "pid": other["pid"],
                    "command": other["command"],
                    "hosts": other["hosts"],
                    "label": label(other),
                }
                for other in entries
                if other["pid"] != entry["pid"]
            ]


def build(include_all_users: bool = False, probe: bool = False) -> list[dict]:
    sockets = listeners.collect(include_all_users=include_all_users)
    containers = docker.port_map()
    pids = sorted({socket["pid"] for socket in sockets})

    table = processes.process_table()
    cwds = processes.cwd_map(pids)
    argvs = processes.argv_map(pids)

    report = []
    for socket in sockets:
        pid = socket["pid"]
        container = containers.get(socket["port"])
        chain = processes.ancestry(pid, table)
        cwd = cwds.get(pid)
        project_name, project_path = processes.project_root(cwd)

        report.append(
            {
                **socket,
                "kind": "docker" if container else "local",
                "container": container,
                "cwd": cwd,
                "project": project_name,
                "project_path": project_path,
                "argv": argvs.get(pid),
                "uptime": table.get(pid, {}).get("etime"),
                "ancestry": chain,
                "launcher": processes.launcher(chain),
                "conflicts": [],
            }
        )

    for entry in report:
        entry["http"] = classify.looks_http(entry)
        entry["liveness"] = classify.liveness(entry["port"]) if probe else None

    _mark_conflicts(report)
    return report


def label(entry: dict) -> str:
    """One-line identity for an entry, used by every renderer."""
    container = entry["container"]
    if container:
        target = container["container"]
        if container["compose_project"]:
            target = f"{container['compose_project']}/{container['compose_service'] or target}"
        return f"{target} -> :{container['container_port']}"
    return entry["project"] or entry["command"]
