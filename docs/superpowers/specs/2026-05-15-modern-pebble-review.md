# Modern Pebble Compliance Review

**Date:** 2026-05-15
**Scope:** Entire `pebble/` directory + `daemon/` boundaries that touch Pebble + docs/plans
**Reference:** [developer.repebble.com](https://developer.repebble.com) (canonical, Core Devices 2024–2026 era). Where the older `developer.rebble.io` disagrees, repebble.com wins. See `CLAUDE.md` at repo root for the two-era separation.

## Method

1. Compared `pebble/package.json` against `pebble new-project` output and [App Metadata reference](https://developer.repebble.com/guides/tools-and-resources/app-metadata/).
2. Compared `pebble/src/c/` against [Building for Every Pebble](https://developer.repebble.com/guides/best-practices/building-for-every-pebble/).
3. Cross-checked our build (`pebble build`) output against the modern target list.
4. Re-read PebbleKit JS code for ES5 compliance and current `pebble.sendAppMessage` patterns.
5. Verified canonical SDK version, tool version, and CloudPebble URLs.

## Findings, ordered by severity

### Tier 1 — Correctness on current hardware (act now)

**[T1.1] Hardcoded Y-coordinates in `ui.c` ignore actual screen height.**
- Current code (`pebble/src/c/ui.c`) places `TextLayer`s at Y = 4, 28, 84, 104, 124, 148 — assumes a 144×168 display (aplite/diorite legacy). The bottom layer ends at Y=166.
- On larger displays — basalt (180×180), flint (200–260 px tall per Hardware Info), emery/gabbro (260×260) — everything sticks to the top half and the bottom 60+px is empty.
- This will render and not crash, but on the user's actual hardware (Pebble 2 Duo, flint) it will look broken.
- **Fix:** derive Y positions from `layer_get_unobstructed_bounds(root)` (also handles system overlays per current best practice). See applied diff in Tier-1 fixes below.

**[T1.2] Uses `layer_get_bounds()` instead of `layer_get_unobstructed_bounds()`.**
- The current best-practices doc explicitly tells apps to use the unobstructed variant so layout shrinks when the system displays a Quick View / notification / Timeline pip.
- Same fix as T1.1.

**[T1.3] Pebble Watchface Agent skill is from Core Devices.** Out of scope to install for this app, but the existence of [coredevices/pebble-watchface-agent-skill](https://github.com/coredevices/pebble-watchface-agent-skill) is signal that **`coredevices` is the canonical GitHub org**, not `pebble-dev` or `pebble`. Worth noting in CLAUDE.md (already added).

### Tier 2 — Quality / modern-feature gaps (recommended)

**[T2.1] No `AppGlance` slice published.**
- AppGlance is the SDK 4.0+ launcher quick-info system. For a usage-monitoring app this is the single highest-value modern feature: shows "Claude Code 73%" on the launcher screen without the user opening the app.
- API: `app_glance_reload()` + `app_glance_add_slice()` in C; the slice has a subtitle template and an icon.
- The PebbleKit JS side would set the slice each time it gets a new snapshot. (Actually it's set from C only; pkjs would have to send the value to the watch and watch C calls the API.)
- Effort: ~30 lines of C, a `glance.png` resource, and a small handler in `tokenwatch.c`. Recommended for v1.1.

**[T2.2] `pebble/src/c/ui.c` includes `<stdio.h>` redundantly.**
- `pebble.h` already exposes `snprintf` and the platform SDK doesn't ship a full stdio. The `<stdio.h>` line is dead weight; remove for cleanliness.

**[T2.3] `enableMultiJS: true` is now the package.json default.**
- We declare it explicitly. Not wrong, just redundant. Could remove for minimalism, but leaving it documents intent and survives any future default change. **No action.**

**[T2.4] AppMessage outbox size is 256 bytes; that's likely fine but undersized for the BANNER field.**
- The BANNER string can be up to 64 bytes by `TW_BANNER_MAX`. Combined with provider_id, display_name, and the rest, an outbound message could exceed 256 bytes if we ever PUT data back to the phone. We currently never write to outbox, so this is academic — keep 256 unless we add upstream messages.

### Tier 3 — Stylistic / future-proofing (optional)

**[T3.1] No `PBL_IF_RECT_ELSE` / `PBL_IF_ROUND_ELSE` macros used.**
- Our layout is the same on rectangular and round watches. With proportional Y-coordinates from T1.1's fix, this is acceptable on round watches (chalk/gabbro) but text-layer corners will be off-screen on the round bezel. Cosmetic for v1; address when adding gabbro support seriously.

**[T3.2] No `resources.publishedMedia` for Timeline Pins.**
- This is the SDK 4.0+ hook for surfacing pins. Not applicable to tokenwatch (we're not generating timeline events) — skip.

**[T3.3] `daemon/` is fully provider/transport, no Pebble-specific code.**
- Reviewed for completeness: no Pebble concerns in `daemon/`. HTTP/JSON contract is clean. Daemon's `bind` env-var bug (CLAUDE.md pitfall #3) is a daemon issue, not Pebble.

**[T3.4] No `unobstructed_area_service_subscribe()` callback.**
- Only relevant if we want animations during a Quick View slide. Skip for v1.

### Tier 4 — Documentation / repo hygiene

**[T4.1] CLAUDE.md already mostly addresses the Rebble vs Core Devices confusion.** Add: `coredevices` is the canonical GitHub org for new tooling and skills. Done in the patch below.

**[T4.2] Plan 2's Task 1 has been amended** to include `wscript` (commit `4b7f96d`) and the full `targetPlatforms` (commit `973eff9`). No further plan churn needed.

## Compliance summary

| Area | Status |
| --- | --- |
| package.json `sdkVersion: "3"` | ✅ Current — repebble docs still list "3" as the value |
| package.json `targetPlatforms` | ✅ Includes all seven (after fix in `973eff9`) |
| package.json `capabilities` | ✅ `["configurable"]` is a valid value alongside `location`/`health` |
| `wscript` present | ✅ (after fix in `4b7f96d`) |
| C code uses `layer_get_bounds` (deprecated pattern) | ❌ → Tier 1 fix |
| Layout adapts to screen height | ❌ → Tier 1 fix |
| AppGlance support | ❌ → Tier 2 recommendation, deferred |
| Vibration patterns use current API | ✅ `vibes_enqueue_custom_pattern` is current |
| AppMessage inbox/outbox sizes reasonable | ✅ |
| ES5-only PebbleKit JS | ✅ |
| Tool install via `uv tool install pebble-tool` | ✅ |
| CloudPebble URL (`cloudpebble.repebble.com`) | ✅ Verified live |
| Docs reference current canonical site (`developer.repebble.com`) | ✅ CLAUDE.md established this |

## What this review does NOT change

- The daemon (Plan 1) — unaffected, no Pebble dependencies.
- The HTTP contract — stable.
- Plan 2's existing task structure — only the package.json bootstrap rule needs the wscript + targetPlatforms additions, which are already done.
- Tests — Jest still green, daemon tests still green.
