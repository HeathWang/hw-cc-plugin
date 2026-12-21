"""在已确认空闲的 iOS 模拟器或指定真机上构建、安装并重新启动 App。"""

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
        sys.exit("未找到该 UDID 对应的可用 iOS 模拟器，请重新核对 Device Hub。")
    device = devices[udid]
    if device["state"] == "Booted":
        return
    if not allow_boot or device["state"] != "Shutdown":
        sys.exit(f"目标模拟器状态为 {device['state']}，请重新核对设备占用情况。")
    if any(other["state"] != "Shutdown" for other in devices.values()):
        sys.exit("已有其他 iOS 模拟器开机或正在切换状态，请等待并复用空闲设备。")
    run("xcrun", "simctl", "bootstatus", udid, "-b")


def check_physical_device(udid):
    # 使用文件兼容不支持 --json-output - 的 Xcode，退出后清理设备清单。
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "devices.json"
        run("xcrun", "devicectl", "list", "devices", "--quiet", "--timeout", "15",
            "--json-output", str(output))
        devices = json.loads(output.read_text())["result"]["devices"]

    for device in devices:
        # 新版清单也包含模拟器。仅按硬件 UDID 匹配，避免混用 CoreDevice ID。
        properties = device.get("properties", {})
        hardware = properties.get("hardware") or device.get("hardwareProperties", {})
        if (not hardware.get("udid") or hardware["udid"].upper() != udid
                or hardware.get("platform") not in ("iOS", "iPadOS")
                or hardware.get("reality") != "physical"):
            continue

        connection = properties.get("connection") or device.get("connectionProperties", {})
        if connection.get("pairingState") != "paired":
            sys.exit("目标真机尚未配对，请在 Device Hub 中完成配对和信任。")
        state = connection.get("state") or connection.get("tunnelState")
        if state == "unavailable":
            sys.exit("目标真机当前不可用，请检查数据线或已配对设备的网络连接。")
        mode = properties.get("state", {}).get("developerModeStatus")
        if mode is None:
            mode = device.get("deviceProperties", {}).get("developerModeStatus")
        if mode == "disabled" or (isinstance(mode, dict) and "disabled" in mode):
            sys.exit("目标真机未开启开发者模式，请开启后重试。")

        # 已配对的无线设备可能尚未建立连接，主动确认可达后再继续。
        if state != "connected":
            run("xcrun", "devicectl", "device", "info", "lockState",
                "--device", udid, "--timeout", "15")
        return
    sys.exit("未找到该硬件 UDID 对应的 iOS 真机，请重新核对 Device Hub。")


def app_product(build, target, platform):
    # 同一 scheme 可能同时构建宿主、扩展和其他 App。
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
        sys.exit(f"无法唯一确定 {platform} App，候选为 {names}。请检查 scheme 或指定 --target。")

    settings = apps[0]["buildSettings"]
    app = Path(settings["TARGET_BUILD_DIR"]) / settings["FULL_PRODUCT_NAME"]
    with (app / "Info.plist").open("rb") as file:
        info = plistlib.load(file)
    expected = "iPhoneOS" if platform == "iphoneos" else "iPhoneSimulator"
    if expected not in info["CFBundleSupportedPlatforms"]:
        sys.exit(f"产物不支持 {expected}，已停止安装 {app}")
    bundle_id = info["CFBundleIdentifier"]
    if not bundle_id or bundle_id != settings["PRODUCT_BUNDLE_IDENTIFIER"]:
        sys.exit(f"产物与构建配置的 Bundle ID 不符，已停止安装 {app}")
    return app, bundle_id


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    project = parser.add_mutually_exclusive_group(required=True)
    project.add_argument("--workspace", help="项目使用的 .xcworkspace 路径")
    project.add_argument("--project", help="独立 .xcodeproj 路径")
    parser.add_argument("--scheme", required=True)
    parser.add_argument("--configuration", default="Debug", help="构建配置，默认 Debug")
    parser.add_argument("--target", help="多个 App 同时构建时指定主 App target")
    parser.add_argument("--device-type", choices=("simulator", "device"), default="simulator",
                        help="默认 simulator，仅在用户明确要求真机时选择 device")
    parser.add_argument("--udid", required=True, type=str.upper, help="模拟器 UDID 或真机硬件 UDID")
    parser.add_argument("--launch-arg", action="append", default=[], metavar="ARG",
                        help="传给 App 的单个启动参数，可重复。以短横线开头时写成 --launch-arg=-flag")
    args = parser.parse_args()

    container = ["-workspace", args.workspace] if args.workspace else ["-project", args.project]
    if not Path(container[1]).is_dir():
        parser.error(f"找不到工程目录 {container[1]}")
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
    print(f"构建 {args.scheme}  {args.configuration}  {destination}  {args.udid}", flush=True)
    print(f"构建日志 {log}", flush=True)
    with log.open("w") as output:
        run(*build, "build", stdout=output, stderr=subprocess.STDOUT)

    app, bundle_id = app_product(build, args.target, platform)
    # 耗时构建期间设备可能已断开，安装前复核且不重启模拟器。
    if physical:
        check_physical_device(args.udid)
    else:
        check_simulator(args.udid)
    print(f"安装 {app}  {bundle_id}", flush=True)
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
        sys.exit(f"{' '.join(error.cmd[:3])} 执行失败，退出码 {error.returncode}。")
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException) as error:
        sys.exit(f"读取构建环境或产物失败，已中止。{error}")
