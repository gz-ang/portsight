# portsight

Shows every listening TCP port on this Mac, and answers *who owns it*:

- **Docker ports** — container name, image, compose project/service, working dir, status, and the full `hostIP:hostPort -> containerPort/tcp` mapping.
- **Local ports** — pid, full argv, uptime, working directory, detected project root, parent-process chain, and a best-effort "launched by" label.
- **Exposure** — flags ports bound to `*` / `0.0.0.0` (reachable from your LAN) versus `127.0.0.1` only.
- **Conflicts** — flags any port claimed by more than one process (the usual reason a request hits the wrong service).

## Usage

```bash
./bin/portsight                      # table
./bin/portsight --format json        # machine readable
./bin/portsight --format swiftbar    # menu bar format
./bin/portsight -p 8080 -p 3306      # filter to specific ports
./bin/portsight --all-users          # include root-owned listeners (needs sudo)
./bin/portsight --probe              # TCP-connect each port to confirm it answers
./bin/portsight --init-config        # write a sample config file
```

Sample:

```
PORT  KIND    WHAT                    DETAIL
3306  docker  mysqldb -> :3306        mysql:8.0 [public] Up 2 hours
8080  local   acme-storefront         pid 32207  up 01-20:17  via bash  ~/code/acme-storefront
```

## Menu bar

Rendered by [SwiftBar](https://github.com/swiftbar/SwiftBar) (`brew install --cask swiftbar`).

`plugins/portsight.60s.sh` is the plugin; the `60s` in the filename is the refresh
interval. Point SwiftBar's plugin folder at `plugins/`:

```bash
defaults write com.ameba.SwiftBar PluginDirectory -string "$PWD/plugins"
open -a SwiftBar
```

The plugin refreshes every 60 seconds and also on click (`refreshOnOpen`), so the
menu is always current without polling hard in the background.

Clicking a port row copies `localhost:PORT`. Each row is also a submenu with its
details plus actions: open in browser, copy
`localhost:PORT`, copy the full command, kill for local processes, tail logs /
shell in / restart / stop for containers.

Destructive actions go through a confirmation dialog naming the process, port and
directory. Force kill (SIGKILL) is doubly gated: hold <kbd>⌥</kbd> to reveal it,
then confirm.

A "Recent activity" section lists the last few ports to appear or disappear.

## Starting it without a terminal

`bin/portsight` is standalone — SwiftBar is only the renderer, and the CLI works
whether or not SwiftBar is running.

To get the menu bar back after a reboot, pick one:

1. **Spotlight / Launchpad** — SwiftBar is an ordinary `.app`.
2. **SwiftBar's own setting** — menu bar icon -> Preferences -> "Start at Login"
   (uses `SMAppService`).
3. **LaunchAgent** — `~/Library/LaunchAgents/com.gz.portsight.swiftbar.plist`,
   installed and active. It runs `open -a SwiftBar` with `RunAtLoad`.

```bash
# status
launchctl print gui/$(id -u)/com.gz.portsight.swiftbar

# stop autostarting
launchctl bootout gui/$(id -u)/com.gz.portsight.swiftbar
rm ~/Library/LaunchAgents/com.gz.portsight.swiftbar.plist
```

Options 2 and 3 are safe together: `open -a` activates the existing instance
rather than starting a second one.

## How it works

| Module | Responsibility |
|---|---|
| `shell.py` | every subprocess call; timeouts, fail-soft (returns `""` on error) |
| `listeners.py` | `lsof -nP -iTCP -sTCP:LISTEN -F` parsing, IPv4/IPv6 merge |
| `docker.py` | `docker ps` -> `{host_port: container}` |
| `processes.py` | cwd, argv, uptime, ancestry walk, project-root detection |
| `report.py` | the join |
| `render.py` | table / json / swiftbar output |
| `classify.py` | HTTP heuristic + on-demand TCP liveness probe |
| `config.py` | optional `~/.config/portsight/config.toml` |
| `history.py` | appear/disappear event log in SwiftBar's plugin cache |
| `notify.py` | macOS notifications via SwiftBar's URL scheme |
| `cli.py` | argparse entry point |
| `bin/psight-confirm` | confirmation dialog wrapper for destructive actions |
| `bin/psight-copy` | clipboard helper |

Docker containers are matched by **published host port**, not by the name of the
process holding the socket. That makes it work identically for Docker Desktop,
OrbStack and Colima.

## Design decisions

**Port conflicts** are detected by grouping on port number. Two processes on one
port is legal — one on IPv4 and one on IPv6, or one on `127.0.0.1` and another on
`*` — but it is the usual cause of "why is my request hitting the old server", so
conflicted ports get a `⚠` in the menu bar title, a red row, and a submenu line
naming the rival process.

**HTTP detection is a heuristic, not a probe.** Port number plus image/command
name decides whether "open in browser" is offered. Speaking to an unknown socket
to find out would write to that service's logs, and greeting-first protocols
(MySQL, SMTP) need protocol-specific handling to sniff reliably — more code than
the answer justifies. The only decision it drives is whether to show a link.

**Liveness probing is opt-in** (`--probe`) and CLI-only. It is a bare TCP connect
with a 250 ms timeout and no payload. It is deliberately off in the menu bar: 35+
connects every 10 seconds is real cost for a signal that is almost always "open",
since the socket is listening by definition. It earns its keep when a process is
wedged with a full accept backlog.

**UDP is not collected.** On a dev laptop the UDP list is mDNS, Bonjour and
similar system chatter; nothing there answers "who has port 3000". Adding it would
mean `lsof -iUDP` and roughly 30 extra rows of noise. Say the word if that changes.

**Ideas taken from [lazydocker](https://github.com/jesseduffield/lazydocker):**
tail logs and shell-into-container are one click away on every Docker port,
because they are what you reach for the moment a port misbehaves. Deliberately
not taken: CPU/memory graphs (`docker stats` is a blocking, expensive call — wrong
shape for a 10-second menu bar refresh) and image/volume pruning (not a question
about ports).

## Configuration

`~/.config/portsight/config.toml`, created by `--init-config`. Every key is
optional and falls back to a default.

| Key | Default | Meaning |
|---|---|---|
| `shortcut` | `CMD+OPTION+P` | Global hotkey for the menu. macOS offers no way to detect a collision with an existing global shortcut, which is exactly why this is configurable |
| `notify` | `true` | Alert when a port newly binds a public address, or a new conflict appears |
| `history` | `true` | Record appear/disappear events |
| `history_limit` | `5000` | Event log is trimmed to this many lines |
| `hidden_ports` | `[]` | Ports to leave out entirely |

`PORTSIGHT_SHORTCUT` and `PORTSIGHT_NOTIFY` environment variables override the
file, so SwiftBar's plugin environment can reconfigure it without editing disk.

### Notes on the SwiftBar integration

- **Actions never go through `sh -c` when an argument can contain arbitrary text.**
  SwiftBar parses `param` values with its own tokeniser, not a shell, so
  shell-quoting inside a quoted param value does not survive. Destructive actions
  and clipboard actions call small helpers in `bin/` with one argument per `paramN`.
- **`bash=` actions run with a minimal PATH**, unlike the plugin script which
  exports its own. `docker` is therefore addressed by absolute path.
- **The first scan is a baseline, not an alert storm.** With no prior state every
  public port looks new; that scan is recorded as already-announced.
- `badge` is documented for menu *items*, so the port count stays plain text
  beside the `cable.coaxial` SF Symbol rather than depending on it in the title.
- **Every port row must start with its port number.** SwiftBar patches menus in
  place via `CollectionDifference` and identifies an item by a shape fingerprint
  whose `titleKey` is the title's *first word* (`MenuItemNode.extractTitleKey`).
  Rows once began with an exposure marker (`! 8080  name`), so every flagged row
  shared one identity and was told apart only by occurrence index. Removing a
  flagged row then shifted every later one, the diff mis-associated them, and a
  contiguous block of rows rendered as disabled until the menu was rebuilt from
  scratch. Leading with the port keeps every fingerprint unique; the marker is a
  suffix.
- **Every port row carries an action.** SwiftBar only attaches an NSMenuItem
  action when a line has an action or a `color=` param
  (`MenubarItem.configureAction`). Actionless rows rely on AppKit's
  actionless-submenu routing, which the incremental patcher does not reliably
  restore, so they render as disabled. Each row therefore copies
  `localhost:PORT` on click — which is also the sensible thing for the row you
  actually aim at.
- **The confirmation dialog must not call `activate`.** Measured on macOS 26:
  `osascript` running `display dialog` takes ~0.13s on its own, but ~80s wall clock
  when preceded by `activate`, which blocks negotiating frontmost-app status. The
  dialog comes to the front without it.

## Known limits

These are measured on macOS, not assumed:

- **Root-owned listeners are invisible** without `sudo`. `lsof` only reports sockets
  owned by the calling user. `--all-users` shells out through `sudo -n`, which needs a
  passwordless sudoers rule for `lsof` to work unattended.
- **"Which terminal is serving it" is usually unanswerable.** Almost no long-running
  dev server keeps a controlling TTY — most are reparented to `launchd` or run under a
  process manager. Additionally macOS blocks reading another process's environment, so
  `TERM_PROGRAM` / `TMUX` sniffing is not possible without root. The launcher label is
  derived from the parent-process chain instead, and falls back to
  "daemonised (reparented to launchd)" when there is nothing better to say.
- **UDP is not shown.** TCP listeners only.
- Container port mapping prefers the IPv4 binding when a port is published on both
  stacks, purely for readability.
