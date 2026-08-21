"""User configuration, read from ~/.config/portsight/config.toml.

The file is optional. Every key falls back to the default below, so a missing or
malformed config degrades to stock behaviour rather than breaking the menu bar.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

CONFIG_PATH = Path.home() / ".config" / "portsight" / "config.toml"

DEFAULTS = {
    # Global hotkey for the menu bar item. macOS exposes no way to detect a
    # collision with an existing global shortcut, so this is configurable by
    # design rather than as a nicety.
    "shortcut": "CMD+OPTION+P",
    "notify": True,
    "history": True,
    "history_limit": 5000,
    "hidden_ports": [],
}

SAMPLE = """# portsight configuration
# Every key is optional.

# Global hotkey for the menu bar item, or "" to disable.
shortcut = "CMD+OPTION+P"

# Notify when a port newly binds to a public address, or a new conflict appears.
notify = true

# Record when ports appear and disappear, so the menu can show "appeared 4m ago".
history = true
history_limit = 5000

# Ports to leave out of the menu entirely.
hidden_ports = []
"""


def load() -> dict:
    settings = dict(DEFAULTS)
    # SwiftBar can inject environment overrides; they win over the file so the
    # plugin can be reconfigured without editing anything on disk.
    try:
        if CONFIG_PATH.is_file():
            with CONFIG_PATH.open("rb") as handle:
                settings.update(tomllib.load(handle))
    except (OSError, tomllib.TOMLDecodeError):
        pass

    override = os.environ.get("PORTSIGHT_SHORTCUT")
    if override is not None:
        settings["shortcut"] = override
    if os.environ.get("PORTSIGHT_NOTIFY") == "false":
        settings["notify"] = False
    return settings


def write_sample() -> Path:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(SAMPLE)
    return CONFIG_PATH
