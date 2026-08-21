"""Thin subprocess helpers. Every external command in portsight goes through here."""

from __future__ import annotations

import subprocess

DEFAULT_TIMEOUT_SECONDS = 10


def run(argv: list[str], timeout: int = DEFAULT_TIMEOUT_SECONDS) -> str:
    """Run a command and return stdout. Returns '' on any failure.

    Port inspection is best-effort: a missing docker daemon or a stuck lsof must
    degrade the report, never crash the menu bar.
    """
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return completed.stdout


def has_command(name: str) -> bool:
    return bool(run(["/usr/bin/which", name], timeout=3).strip())
