# tokenwatch daemon

Local Claude Code usage daemon for the [tokenwatch Pebble app](../docs/superpowers/specs/2026-05-14-tokenwatch-design.md).

## Dev

```bash
cd daemon
uv sync
uv run pytest
uv run python -m tokenwatch  # start the server
```
