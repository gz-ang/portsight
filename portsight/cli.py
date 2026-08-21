"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
import time

from . import config, history, notify, render, report

FORMATTERS = {
    "table": render.as_table,
    "json": render.as_json,
    "swiftbar": render.as_swiftbar,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="portsight",
        description="Show listening TCP ports with Docker and project attribution.",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=sorted(FORMATTERS),
        default="table",
        help="output format (default: table)",
    )
    parser.add_argument(
        "--all-users",
        action="store_true",
        help="include root-owned listeners (requires passwordless sudo for lsof)",
    )
    parser.add_argument(
        "--init-config",
        action="store_true",
        help=f"write a sample config to {config.CONFIG_PATH} and exit",
    )
    parser.add_argument(
        "--probe",
        action="store_true",
        help="TCP-connect each port to check it still answers (no payload sent)",
    )
    parser.add_argument(
        "-p",
        "--port",
        type=int,
        action="append",
        help="only show these ports (repeatable)",
    )
    options = parser.parse_args(argv)
    settings = config.load()

    if options.init_config:
        print(f"config: {config.write_sample()}")
        return 0

    entries = report.build(include_all_users=options.all_users, probe=options.probe)

    hidden = set(settings.get("hidden_ports") or [])
    if hidden:
        entries = [entry for entry in entries if entry["port"] not in hidden]

    # History and notifications track the full picture, so they run before any
    # --port filter narrows it down.
    if settings.get("history"):
        state = history.update(entries, limit=settings.get("history_limit", 5000))
        for entry in entries:
            tracked = state.get(f"{entry['port']}:{entry['pid']}")
            if tracked:
                entry["appeared"] = history.describe_age(time.time() - tracked["first_seen"])
        if settings.get("notify"):
            notify.announce(entries, state)
            history.save(state)

    if options.port:
        wanted = set(options.port)
        entries = [entry for entry in entries if entry["port"] in wanted]

    if options.format == "swiftbar":
        print(render.as_swiftbar(entries, settings))
    else:
        print(FORMATTERS[options.format](entries))
    return 0


if __name__ == "__main__":
    sys.exit(main())
