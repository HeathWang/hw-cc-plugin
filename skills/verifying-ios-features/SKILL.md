---
name: verifying-ios-features
description: Use when verifying iOS changes or regressions, debugging a live app in Xcode Device Hub, or comparing iOS screens with Figma or screenshots.
---

# Verify iOS features

Follow the request and repo policy (automatic or opt-in verification). Skip runtime checks for docs, Q&A and build-only tasks.

| Task | Scope |
|---|---|
| Live screen, response or debugger | Confirm device. Preserve drafts, process, breakpoints and screen. No rebuild, install or restart. |
| New code | Build, install, launch, confirm the foreground app and test from the real entry point. |
| Screenshot | Compare visible details in matching states only. |

Check docs, scheme and code for expected behavior, minimum OS, configuration, account, backend and argument/environment precedence. **Shared and production data default to read-only**, even on localhost. Verify isolation and disposable data before writes or payments.

## Select one device

Default to Simulator regardless of model, connection or Hub selection. Use hardware only on explicit request, including “my connected phone.” Report blockers without switching types. List other devices' results separately.

Match model, OS and full UDID. Use that UDID throughout, never `booted`. Prefer Xcode → Open Developer Tool → Device Hub (Info for duplicates). When `cua_repl` is available, run `var hub = await cua.getApp("DeviceHub")` alone first, then follow its API guide.

### Simulator

**One simulator per Mac, one task at a time, including CLI tests.** Cross-check `xcrun simctl list devices booted` and `xcrun simctl list devices available` against Xcode Run/Test, `xcodebuild` destinations and other agents' activity.

- **Busy or starting** — Finish independent work, notify the user, poll every 30–60 seconds and resume automatically on the same UDID once idle. Never start another simulator, clone, switch, reinstall, interrupt or skip verification to bypass the wait.
- **Idle** — Reuse a compatible simulator. Run `xcrun simctl bootstatus "$UDID" -b` only when all are off and nobody is starting one. Report missing models or runtimes. If Hub fails, use Simulator with the same UDID.
- **Without GUI control** — Use `simctl` for device selection, launch and screenshots, and targeted XCUITest for interactions.

### Physical device

Match `xcrun devicectl list devices` to connected `physical` hardware in Hub (USB or paired network). If unclear, run `OUT=$(mktemp -d)` then `xcrun devicectl list devices --json-output "$OUT/devices.json"`. Use `result.devices[].properties.hardware.udid` (legacy `hardwareProperties.udid`). Top-level `identifier` is the CoreDevice ID. Delete the inventory. Ask if still ambiguous.

Confirm unlock, trust and Developer Mode. Check signing profile, certificate, device coverage and separate UI runner signing before installation. Preserve app, Team and bundle ID if blocked.

## Run changes

Choose the project command, Xcode Product → Run or the [helper](scripts/build_run.py). Prefer Xcode for custom Run settings. The helper reinstalls and relaunches without inheriting them.

Set `SKILL_DIR` to this file's absolute directory in each shell. From the repo root, adapt this CocoaPods example. Use `-fixture` only with project support and a running isolated service.

```bash
python3 "${SKILL_DIR:?}/scripts/build_run.py" \
  --workspace Notes.xcworkspace --scheme Notes --configuration Debug \
  --udid "${UDID:?}" --launch-arg=-fixture
```

Use `--project` for standalone projects, `--target` for multiple apps, `--device-type device` for hardware and `--launch-arg=value` per argument.

- **Build** — Check the exit code even with `tee`. On failure inspect the first relevant log error. Never install stale builds.
- **Deploy** — The helper locates the app via build settings, checks platform and bundle ID, then uses `simctl` or `devicectl`. Launch after install-only scripts. Confirm debugger attachment for breakpoints.
- **XCTest/XCUITest** — Verify `launchArguments` and backend on each launch. Keep the project and scheme. Use `xcodebuild test -destination "platform=iOS Simulator,id=$UDID" -parallel-testing-enabled NO -only-testing:Target/Class/method` to prevent clones. Hardware uses `platform=iOS,id=$UDID`. Check counts, failures and skips. Restore prerequisites before reruns.

## Observe and report

- Reuse the live screen or select **View Screen** on hardware. If accessibility (AX) exposes only Hub controls, use fresh screenshots. For brief feedback, run `await hub.click([x, y])` immediately followed by `await hub.getAXStateAndScreenshot()` in one call. Check the outcome before retrying safely.
- If control blocks camera or microphone access, pause control, preserve debugging, ask the user to capture on-device and reconnect to verify.
- Check layout, feedback, state on return and relevant empty/error/retry states. For designs, convert to points using logical screen width. Check spacing, truncation, overlap and assets.
- After fixes, rebuild and retest on the same device. Recapture affected states and cite only evidence from the final build.
- Wait for the expected screen or control. Inspect each capture and retry within a timeout if still loading. Use `OUT=$(mktemp -d)` then `xcrun simctl io "$UDID" screenshot "$OUT/result.png"` or Hub on hardware. Verify path and time. Keep sensitive captures local.
- Restore simulator settings you changed and preserve existing sessions. Stop only services you started. Never leave the app pointing to a stopped service.

Report device type/model/OS, configuration, environment and separate build/install/launch results. Identify reused sessions without assuming current code. For each path give expected and observed behavior, evidence path and verdict.

**Pass** confirmed matches. **Fail** confirmed mismatches. Mark skipped, view-only or unconfirmed actions **unverified**. Distinguish trigger, outcome and persistence. Toasts or mocks alone cannot establish success. Note mocks, discrepancies, blockers and gaps.
