"""Attribute a non-Docker listener to a project and a launcher.

macOS blocks reading another process's environment, so TERM_PROGRAM / tmux
sniffing is impossible without root. Attribution therefore relies on three
signals that are readable for same-user processes: working directory, argv,
and the parent-process chain.
"""

from __future__ import annotations

import os
from .shell import run

LSOF = "/usr/sbin/lsof"
PS = "/bin/ps"
MAX_ANCESTRY_DEPTH = 12

# Manifest filenames checked when no .git directory is found, ordered by how
# strongly they identify a project root.
PROJECT_MANIFESTS = (
    "package.json",
    "composer.json",
    "go.mod",
    "pyproject.toml",
    "Cargo.toml",
    "docker-compose.yml",
)

# comm value -> human label for the thing that launched the server.
LAUNCHER_LABELS = {
    "ghostty": "Ghostty",
    "iTerm2": "iTerm2",
    "Terminal": "Terminal.app",
    "wezterm-gui": "WezTerm",
    "stable": "Warp",
    "kitty": "kitty",
    "alacritty": "Alacritty",
    "tmux": "tmux",
    "Code Helper": "VS Code",
    "Code": "VS Code",
    "Electron": "Electron app",
    "PM2": "pm2 daemon",
    "launchd": "launchd (daemon)",
}


def cwd_map(pids: list[int]) -> dict[int, str]:
    """Return {pid: cwd} for the given pids in a single lsof call."""
    if not pids:
        return {}
    raw = run([LSOF, "-a", "-p", ",".join(str(p) for p in pids), "-d", "cwd", "-Fpn"])
    result: dict[int, str] = {}
    pid = None
    for line in raw.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            result[pid] = line[1:]
    return result


def process_table() -> dict[int, dict]:
    """One snapshot of every process: ppid, comm, argv, elapsed time."""
    raw = run([PS, "-Ao", "pid=,ppid=,etime=,comm="])
    table: dict[int, dict] = {}
    for line in raw.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid, ppid, etime, comm = parts
        if not pid.isdigit():
            continue
        table[int(pid)] = {
            "ppid": int(ppid) if ppid.isdigit() else 0,
            "etime": etime,
            "comm": os.path.basename(comm),
        }
    return table


def argv_map(pids: list[int]) -> dict[int, str]:
    if not pids:
        return {}
    raw = run([PS, "-o", "pid=,args=", "-p", ",".join(str(p) for p in pids)])
    result: dict[int, str] = {}
    for line in raw.splitlines():
        pid, _, args = line.strip().partition(" ")
        if pid.isdigit():
            result[int(pid)] = args.strip()
    return result


def ancestry(pid: int, table: dict[int, dict]) -> list[str]:
    """Walk up the parent chain, returning comm names from parent to init."""
    chain: list[str] = []
    current = table.get(pid, {}).get("ppid", 0)
    for _ in range(MAX_ANCESTRY_DEPTH):
        if current <= 1:
            break
        entry = table.get(current)
        if entry is None:
            break
        chain.append(entry["comm"])
        current = entry["ppid"]
    return chain


def launcher(chain: list[str]) -> str:
    for comm in chain:
        if comm in LAUNCHER_LABELS:
            return LAUNCHER_LABELS[comm]
    if not chain:
        return "daemonised (reparented to launchd)"
    return chain[-1]


def project_root(cwd: str | None) -> tuple[str | None, str | None]:
    """Walk up from cwd to the nearest project root. Returns (name, path)."""
    if not cwd or not os.path.isdir(cwd):
        return None, None
    path = os.path.abspath(cwd)
    while True:
        if os.path.isdir(os.path.join(path, ".git")):
            return os.path.basename(path), path
        for manifest in PROJECT_MANIFESTS:
            if os.path.isfile(os.path.join(path, manifest)):
                return os.path.basename(path), path
        parent = os.path.dirname(path)
        if parent == path:
            return None, None
        path = parent
