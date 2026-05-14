# tokenwatch Pebble app

Phone companion (PebbleKit JS) + C watch app for the [tokenwatch design](../docs/superpowers/specs/2026-05-14-tokenwatch-design.md).

## Dev

```bash
# Install Pebble SDK once via Rebble: https://help.rebble.io/sdk/
pebble build                       # compile both C and JS
pebble install --emulator basalt   # flash to emulator
pebble install --phone <IP>        # flash to physical watch via phone IP
npm test                           # run pkjs unit tests
```

The phone companion expects the [daemon](../daemon/README.md) to be reachable. Configure the daemon URL, bearer token, and polling interval via the Pebble phone app's app-settings screen (rendered from `src/pkjs/config.js`).
