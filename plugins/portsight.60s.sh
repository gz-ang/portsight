#!/bin/bash
# <bitbar.title>Portsight</bitbar.title>
# <bitbar.desc>Listening TCP ports with Docker container mapping and project attribution.</bitbar.desc>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideLastUpdated>true</swiftbar.hideLastUpdated>
# <swiftbar.refreshOnOpen>true</swiftbar.refreshOnOpen>
# <swiftbar.environment>[PORTSIGHT_SHORTCUT=CMD+OPTION+P, PORTSIGHT_NOTIFY=true]</swiftbar.environment>

# SwiftBar launches plugins with a minimal PATH; docker and python3 live outside it.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

# Locate the repo relative to this plugin file so the checkout can live
# anywhere. SwiftBar sets SWIFTBAR_PLUGIN_PATH; fall back to $0 when run by hand.
PLUGIN="${SWIFTBAR_PLUGIN_PATH:-$0}"
REPO="$(cd "$(dirname "$PLUGIN")/.." && pwd)"

exec "$REPO/bin/portsight" --format swiftbar
