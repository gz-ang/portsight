"""Output renderers: plain table, JSON, and SwiftBar menu format."""

from __future__ import annotations

import json
import shlex
import shutil
import time
from pathlib import Path

from . import history
from .config import CONFIG_PATH
from .report import label

KILL = "/bin/kill"
SHELL = "/bin/sh"
BIN_DIR = Path(__file__).resolve().parent.parent / "bin"
CONFIRM = str(BIN_DIR / "psight-confirm")
COPY = str(BIN_DIR / "psight-copy")
# SwiftBar launches `bash=` actions with a minimal PATH, so docker must be
# addressed absolutely — unlike inside the plugin script, which exports its own.
DOCKER_BIN = shutil.which("docker") or "/usr/local/bin/docker"


def _now() -> float:
    return time.time()


MAX_ARGV_DISPLAY = 120



def as_json(report: list[dict]) -> str:
    return json.dumps(report, indent=2)


def as_table(report: list[dict]) -> str:
    if not report:
        return "No listening TCP ports visible for this user."

    rows = [("PORT", "KIND", "WHAT", "DETAIL")]
    for entry in report:
        port = f"{entry['port']}!" if entry["conflicts"] else str(entry["port"])
        rows.append((port, entry["kind"], label(entry), _detail(entry)))

    widths = [max(len(row[i]) for row in rows) for i in range(3)]
    lines = []
    for index, row in enumerate(rows):
        lines.append(
            f"{row[0]:<{widths[0]}}  {row[1]:<{widths[1]}}  {row[2]:<{widths[2]}}  {row[3]}"
        )
        if index == 0:
            lines.append("-" * (sum(widths) + 6 + len(row[3])))
    return "\n".join(lines)


def _detail(entry: dict) -> str:
    container = entry["container"]
    if container:
        exposure = "public" if entry["is_public"] else "localhost"
        parts = [f"{container['image']} [{exposure}] {container['status']}"]
    else:
        parts = [f"pid {entry['pid']}"]
        if entry["uptime"]:
            parts.append(f"up {entry['uptime']}")
        parts.append(f"via {entry['launcher']}")
        if entry["cwd"]:
            parts.append(entry["cwd"])
    if entry["liveness"]:
        parts.append(f"probe:{entry['liveness']}")
    if entry["conflicts"]:
        rivals = ", ".join(conflict["label"] for conflict in entry["conflicts"])
        parts.append(f"CONFLICT with {rivals}")
    return "  ".join(parts)


def _quoted(command: str) -> str:
    """SwiftBar params for running a shell one-liner without a terminal."""
    return f'bash="{SHELL}" param1="-c" param2={shlex.quote(command)} terminal=false refresh=true'


def _confirmed(prompt: str, detail: str, button: str, command: list[str]) -> str:
    """Wrap a destructive command in a confirmation dialog.

    psight-confirm is invoked directly rather than through `sh -c`. Routing it
    through a shell would mean shell-quoting inside a SwiftBar param value, and
    SwiftBar parses that value with its own tokeniser, not a shell — the nested
    quotes do not survive. Each argument becomes its own paramN instead.

    Indexing starts at param1: SwiftBar orders parameters by index, so this
    behaves the same whether or not param0 is supported.
    """
    params = " ".join(
        f'param{index}="{str(value).replace(chr(34), chr(39))}"'
        for index, value in enumerate([prompt, detail, button, *command], start=1)
    )
    return f'bash="{CONFIRM}" {params} terminal=false refresh=true'


def _copies(text: str) -> str:
    return f'bash="{COPY}" param1="{text.replace(chr(34), chr(39))}" terminal=false'


def _interactive(command: str) -> str:
    """SwiftBar params for a command that needs a visible terminal."""
    return f'bash="{SHELL}" param1="-c" param2={shlex.quote(command)} terminal=true'


def as_swiftbar(report: list[dict], settings: dict | None = None) -> str:
    settings = settings or {}
    docker_entries = [e for e in report if e["kind"] == "docker"]
    local_entries = [e for e in report if e["kind"] == "local"]

    conflicted = sorted({e["port"] for e in report if e["conflicts"]})
    # `badge` is documented for menu items, not the menu bar title, so the count
    # stays plain text next to the symbol rather than relying on it.
    header = [f"{len(report)} ports", "| sfimage=cable.coaxial"]
    if conflicted:
        header[0] += f" ⚠{len(conflicted)}"
        header.append("sfcolor=#e05252")
    if settings.get("shortcut"):
        header.append(f"shortcut={settings['shortcut']}")

    lines = [" ".join(header), "---"]

    if conflicted:
        ports = ", ".join(str(port) for port in conflicted)
        lines.append(f"Port conflicts: {ports} | color=#e05252 font=Menlo")
        lines.append("---")

    lines.append("Legend | size=11 color=#888888")
    lines.append("  !  reachable from your network (bound to * or 0.0.0.0) | font=Menlo")
    lines.append("  \u26a0  port claimed by more than one process | font=Menlo")
    lines.append("     (blank) localhost only | font=Menlo")
    lines.append("---")

    for title, entries in (("Docker", docker_entries), ("Local", local_entries)):
        if not entries:
            continue
        lines.append(f"{title} ({len(entries)}) | size=11 color=#888888")
        for entry in entries:
            lines.extend(_swiftbar_entry(entry))
        lines.append("---")

    events = history.recent_events(8) if settings.get("history") else []
    if events:
        lines.append("Recent activity | size=11 color=#888888")
        for event in events:
            when = history.describe_age(max(0.0, _now() - event["at"]))
            if event["kind"] == "appear":
                lines.append(f"  +{event['port']}  {event['what']}  {when} | font=Menlo")
            else:
                lines.append(
                    f"  -{event['port']}  gone after "
                    f"{history.describe_age(event.get('lived', 0)).replace(' ago', '')}"
                    f"  {when} | font=Menlo"
                )
        lines.append("---")

    lines.append("Refresh | refresh=true")
    lines.append(f"Edit config | bash=\"/usr/bin/open\" param1=\"-t\" param2=\"{CONFIG_PATH}\" terminal=false")
    return "\n".join(lines)


def _swiftbar_entry(entry: dict) -> list[str]:
    port = entry["port"]
    if entry["conflicts"]:
        marker, colour = "  \u26a0", " color=#e05252"
    elif entry["is_public"]:
        marker, colour = "  !", ""
    else:
        marker, colour = "", ""
    # The port number must come first. SwiftBar's menu diffing fingerprints an
    # item by its first word (MenuItemNode.extractTitleKey), so a leading marker
    # would make every flagged row share one identity, distinguished only by
    # occurrence index. Removing one row then shifts every later row's index and
    # the diff patches the wrong NSMenuItems, leaving a contiguous block of
    # items disabled until the menu is rebuilt from scratch.
    # Every port row carries a real action, deliberately. SwiftBar only attaches
    # an NSMenuItem action when a line has an action or a `color=` param
    # (MenubarItem.configureAction); actionless rows fall back to AppKit's
    # submenu routing, which its incremental menu patcher does not always
    # restore — leaving rows rendered as disabled until a full rebuild. Giving
    # the row an action sidesteps that path, and makes clicking the row itself
    # do the obvious thing.
    lines = [
        f"{port}  {label(entry)}{marker} | font=Menlo{colour} "
        f"{_copies(f'localhost:{port}')}"
    ]

    for conflict in entry["conflicts"]:
        lines.append(
            f"-- also on this port: {conflict['label']} (pid {conflict['pid']}, "
            f"{', '.join(conflict['hosts'])}) | color=#e05252 font=Menlo"
        )

    container = entry["container"]
    if container:
        lines.append(f"-- container: {container['container']} | font=Menlo")
        lines.append(f"-- image: {container['image']} | font=Menlo")
        lines.append(
            f"-- mapping: {container['host_ip']}:{port} -> {container['container_port']}/tcp | font=Menlo"
        )
        if container["compose_project"]:
            lines.append(f"-- compose: {container['compose_project']} | font=Menlo")
        if container["working_dir"]:
            lines.append(f"-- dir: {container['working_dir']} | font=Menlo")
        lines.append(f"-- status: {container['status']} | font=Menlo")
        cid = container["container_id"]
        lines.append("-----")
        # Logs and shell are borrowed from lazydocker: the two things you
        # actually want the moment a port misbehaves.
        lines.append(
            f"-- Tail logs | {_interactive(f'{DOCKER_BIN} logs -f --tail 200 {cid}')}"
        )
        lines.append(
            f"-- Shell into container | {_interactive(f'{DOCKER_BIN} exec -it {cid} sh')}"
        )
        name = container["container"]
        target = f"{container['image']} — published on port {port}"
        restart = _confirmed(f"Restart {name}?", target, "Restart", [DOCKER_BIN, "restart", cid])
        stop = _confirmed(f"Stop {name}?", target, "Stop", [DOCKER_BIN, "stop", cid])
        lines.append(f"-- Restart container | {restart}")
        lines.append(f"-- Stop container | {stop}")
    else:
        lines.append(f"-- process: {entry['command']} (pid {entry['pid']}) | font=Menlo")
        if entry["argv"]:
            argv = entry["argv"]
            shown = argv[:MAX_ARGV_DISPLAY] + ("…" if len(argv) > MAX_ARGV_DISPLAY else "")
            # Clicking closes the menu, so there is no expand-in-place. The full
            # command lives in the hover tooltip and in a copy action below.
            tooltip = argv.replace(chr(34), chr(39))
            lines.append(f'-- argv: {shown} | font=Menlo tooltip="{tooltip}"')
        if entry["uptime"]:
            lines.append(f"-- uptime: {entry['uptime']} | font=Menlo")
        lines.append(f"-- launched by: {entry['launcher']} | font=Menlo")
        if entry["ancestry"]:
            lines.append(f"-- chain: {' < '.join(entry['ancestry'])} | font=Menlo")
        if entry["cwd"]:
            lines.append(f"-- cwd: {entry['cwd']} | font=Menlo")
        if entry["project_path"]:
            lines.append(f"-- project: {entry['project']} | font=Menlo")
        lines.append("-----")
        pid = entry["pid"]
        what = entry["project"] or entry["command"]
        detail = f"{entry['command']} on port {port}" + (
            f" — {entry['cwd']}" if entry["cwd"] else ""
        )
        term = _confirmed(f"Kill {what} (pid {pid})?", detail, "Kill", [KILL, "-TERM", str(pid)])
        lines.append(f"-- Kill (SIGTERM) | {term}")
        # SIGKILL is doubly gated: hidden unless Option is held, then confirmed.
        force = _confirmed(
            f"Force kill {what} (pid {pid})?",
            detail + " — no chance to shut down cleanly",
            "Force kill",
            [KILL, "-KILL", str(pid)],
        )
        lines.append(f"-- Force kill (SIGKILL) | alternate=true {force}")

    lines.append("-----")
    # Offering a browser link for a MySQL or Redis port is noise, so it is
    # gated on the HTTP heuristic.
    if entry["http"]:
        lines.append(f"-- Open http://localhost:{port} | href=http://localhost:{port}")
    lines.append(f"-- Copy localhost:{port} | {_copies(f'localhost:{port}')}")
    if entry["argv"]:
        lines.append(f"-- Copy full command | {_copies(entry['argv'])}")
    lines.append(f"-- Bound on: {', '.join(entry['hosts'])} | font=Menlo")
    if entry.get("appeared"):
        lines.append(f"-- First seen: {entry['appeared']} | font=Menlo")
    return lines
