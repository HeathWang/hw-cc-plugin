"""Build, install and relaunch an app on an idle simulator or a specified iOS device."""

import argparse
import json
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path


def run(*command, **options):
    return subprocess.run(command, check=True, **options)


def check_simulator(udid, *, allow_boot=False):
    result = run("xcrun", "simctl", "list", "devices", "available", "--json",
                 stdout=subprocess.PIPE)
    devices = {
        device["udid"]: device
        for runtime, group in json.loads(result.stdout)["devices"].items()
        if ".SimRuntime.iOS-" in runtime
        for device in group if device["isAvailable"]
    }
    if udid not in devices:
        sys.exit("No available iOS simulator matches this UDID. Check Device Hub.")
    device = devices[udid]
    if device["state"] == "Booted":
        return
    if not allow_boot or device["state"] != "Shutdown":
        sys.exit(f"Simulator state is {device['state']}. Recheck availability.")
    if any(other["state"] != "Shutdown" for other in devices.values()):
        sys.exit("Another simulator is active or changing state. Wait and reuse it when idle.")
    run("xcrun", "simctl", "bootstatus", udid, "-b")


def check_physical_device(udid):
    # Older Xcode versions require a file for --json-output.
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "devices.json"
        run("xcrun", "devicectl", "list", "devices", "--quiet", "--timeout", "15",
            "--json-output", str(output))
        devices = json.loads(output.read_text())["result"]["devices"]

    for device in devices:
        # Device lists may include simulators. Match physical hardware by UDID.
        properties = device.get("properties", {})
        hardware = properties.get("hardware") or device.get("hardwareProperties", {})
        if (not hardware.get("udid") or hardware["udid"].upper() != udid
                or hardware.get("platform") not in ("iOS", "iPadOS")
                or hardware.get("reality") != "physical"):
            continue

        connection = properties.get("connection") or device.get("connectionProperties", {})
        if connection.get("pairingState") != "paired":
            sys.exit("Pair the device and establish trust in Device Hub.")
        state = connection.get("state") or connection.get("tunnelState")
        if state == "unavailable":
            sys.exit("Device unavailable. Check the cable or network connection.")
        mode = properties.get("state", {}).get("developerModeStatus")
        if mode is None:
            mode = device.get("deviceProperties", {}).get("developerModeStatus")
        if mode == "disabled" or (isinstance(mode, dict) and "disabled" in mode):
            sys.exit("Enable Developer Mode and retry.")

        # A paired wireless device may still need to connect.
        if state != "connected":
            run("xcrun", "devicectl", "device", "info", "lockState",
                "--device", udid, "--timeout", "15")
        return
    sys.exit("No iOS device matches this hardware UDID. Check Device Hub.")


def app_product(build, target, platform):
    # A scheme can build several apps and extensions.
    result = run(*build, "-showBuildSettings", "-json", stdout=subprocess.PIPE)
    apps = []
    for item in json.loads(result.stdout):
        settings = item["buildSettings"]
        if (settings.get("PRODUCT_TYPE") == "com.apple.product-type.application"
                and settings.get("PLATFORM_NAME") == platform
                and (not target or item["target"] == target)):
            apps.append(item)
    if len(apps) != 1:
        names = [item["target"] for item in apps]
        sys.exit(f"Expected one {platform} app, found {names}. Check the scheme or specify --target.")

    settings = apps[0]["buildSettings"]
    app = Path(settings["TARGET_BUILD_DIR"]) / settings["FULL_PRODUCT_NAME"]
    with (app / "Info.plist").open("rb") as file:
        info = plistlib.load(file)
    expected = "iPhoneOS" if platform == "iphoneos" else "iPhoneSimulator"
    if expected not in info["CFBundleSupportedPlatforms"]:
        sys.exit(f"Expected {expected}. Skipping incompatible app {app}.")
    bundle_id = info["CFBundleIdentifier"]
    if not bundle_id or bundle_id != settings["PRODUCT_BUNDLE_IDENTIFIER"]:
        sys.exit(f"Bundle ID mismatch for {app}. Installation stopped.")
    return app, bundle_id


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    project = parser.add_mutually_exclusive_group(required=True)
    project.add_argument("--workspace", help="Path to .xcworkspace")
    project.add_argument("--project", help="Path to standalone .xcodeproj")
    parser.add_argument("--scheme", required=True)
    parser.add_argument("--configuration", default="Debug", help="Build configuration (default Debug)")
    parser.add_argument("--target", help="App target for multi-app schemes")
    parser.add_argument("--device-type", choices=("simulator", "device"), default="simulator",
                        help="Default simulator. Use device only on explicit request.")
    parser.add_argument("--udid", required=True, type=str.upper, help="Simulator UDID or hardware UDID")
    parser.add_argument("--launch-arg", action="append", default=[], metavar="ARG",
                        help="Repeat per argument. Use --launch-arg=-flag for flags.")
    args = parser.parse_args()

    container = ["-workspace", args.workspace] if args.workspace else ["-project", args.project]
    if not Path(container[1]).is_dir():
        parser.error(f"Cannot find project directory {container[1]}")
    physical = args.device_type == "device"
    if physical:
        check_physical_device(args.udid)
        destination, platform = "iOS", "iphoneos"
    else:
        check_simulator(args.udid, allow_boot=True)
        destination, platform = "iOS Simulator", "iphonesimulator"
    build = ["xcodebuild", *container, "-scheme", args.scheme,
             "-configuration", args.configuration,
             "-destination", f"platform={destination},id={args.udid}"]
    log = Path(tempfile.mkdtemp(prefix="ios-verify-")) / "build.log"
    print(f"Building {args.scheme}  {args.configuration}  {destination}  {args.udid}", flush=True)
    print(f"Build log {log}", flush=True)
    with log.open("w") as output:
        run(*build, "build", stdout=output, stderr=subprocess.STDOUT)

    app, bundle_id = app_product(build, args.target, platform)
    # Recheck after the build without restarting a simulator that went offline.
    if physical:
        check_physical_device(args.udid)
    else:
        check_simulator(args.udid)
    print(f"Installing {app}  {bundle_id}", flush=True)
    if physical:
        run("xcrun", "devicectl", "device", "install", "app", "--device", args.udid, str(app))
        run("xcrun", "devicectl", "device", "process", "launch", "--device", args.udid,
            "--terminate-existing", bundle_id, "--", *args.launch_arg)
    else:
        run("xcrun", "simctl", "install", args.udid, str(app))
        run("xcrun", "simctl", "launch", "--terminate-running-process", args.udid,
            bundle_id, *args.launch_arg)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"{' '.join(error.cmd[:3])} failed with exit code {error.returncode}.")
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException) as error:
        sys.exit(f"Cannot read the build environment or product. {error}")
