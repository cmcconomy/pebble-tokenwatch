# tokenwatch daemon

Local Claude Code usage daemon for the [tokenwatch Pebble app](../docs/superpowers/specs/2026-05-14-tokenwatch-design.md).

## Dev

```bash
cd daemon
uv sync
uv run pytest
uv run python -m tokenwatch  # start the server
```

## Running as a launchd agent (macOS)

```bash
sed \
  -e "s|__UV_BIN__|$(which uv)|g" \
  -e "s|__DAEMON_DIR__|$(pwd)|g" \
  -e "s|__HOME__|$HOME|g" \
  daemon/ops/com.tokenwatch.daemon.plist.template \
  > ~/Library/LaunchAgents/com.tokenwatch.daemon.plist

launchctl load ~/Library/LaunchAgents/com.tokenwatch.daemon.plist
```

Set the bearer token (env var beats config file):

```bash
launchctl setenv TOKENWATCH_BEARER_TOKEN "$(openssl rand -base64 32)"
launchctl kickstart -k gui/$UID/com.tokenwatch.daemon
```
