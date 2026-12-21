"""用临时构建产物测试部署流程，始终隔离本机的 Xcode 和设备。"""

import contextlib
import io
import json
import plistlib
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/verifying-ios-features/scripts/build_run.py"


class BuildRunTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.project = self.root / "Notes.xcodeproj"
        self.project.mkdir()
        self.app = self.root / "Notes Beta.app"
        self.app.mkdir()
        self.sim = {"udid": "SIM", "name": "Test", "state": "Booted", "isAvailable": True}
        self.devices = [self.sim]
        self.hardware = {"udid": "PHONE", "platform": "iOS", "reality": "physical"}
        self.connection = {"pairingState": "paired", "state": "connected"}
        self.platform = "iphonesimulator"
        self.info = {"CFBundleIdentifier": "org.example.beta", "CFBundleSupportedPlatforms": ["iPhoneSimulator"]}
        self.commands = []
        self.disconnect = False

    def command(self, args, **kwargs):
        args = list(map(str, args))
        self.commands.append(args)
        if args[:4] == ["xcrun", "simctl", "list", "devices"]:
            data = {"devices": {"com.apple.CoreSimulator.SimRuntime.iOS-18-0": self.devices}}
        elif args[:4] == ["xcrun", "devicectl", "list", "devices"]:
            device = {"identifier": "CORE", "properties": {"hardware": self.hardware, "connection": self.connection}}
            output = Path(args[args.index("--json-output") + 1])
            output.write_text(json.dumps({"result": {"devices": [device]}}))
            return
        elif "-showBuildSettings" in args:
            data = [{"target": "Notes", "buildSettings": {
                "PRODUCT_TYPE": "com.apple.product-type.application", "PLATFORM_NAME": self.platform,
                "TARGET_BUILD_DIR": str(self.root), "FULL_PRODUCT_NAME": self.app.name,
                "PRODUCT_BUNDLE_IDENTIFIER": "org.example.beta",
            }}]
        elif args[0] == "xcodebuild" and "build" in args:
            (self.app / "Info.plist").write_bytes(plistlib.dumps(self.info))
            if self.disconnect:
                self.connection["state"] = "unavailable"
            return
        else:
            return
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(data).encode())

    def invoke(self, udid, *options):
        args = [str(SCRIPT), "--project", str(self.project), "--scheme", "Notes", "--udid", udid, *options]
        with patch.object(sys, "argv", args), patch("subprocess.run", self.command), \
                patch("tempfile.tempdir", str(self.root)), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(SCRIPT), run_name="__main__")

    def test_launches_scheme_product_with_separate_arguments(self):
        try:
            self.invoke("SIM", "--launch-arg=-fixture", "--launch-arg=Two words")
        except SystemExit as error:
            self.fail(f"无法向 App 传入启动参数，退出码 {error}")
        self.assertIn(["xcrun", "simctl", "install", "SIM", str(self.app)], self.commands)
        self.assertEqual(self.commands[-1], ["xcrun", "simctl", "launch", "--terminate-running-process",
                                             "SIM", "org.example.beta", "-fixture", "Two words"])

    def test_does_not_boot_a_second_simulator(self):
        self.devices.append(dict(self.sim, udid="OTHER"))
        self.sim["state"] = "Shutdown"
        with self.assertRaises(SystemExit):
            self.invoke("SIM")
        self.assertFalse(any("bootstatus" in cmd or "install" in cmd for cmd in self.commands))

    def test_mismatched_product_is_never_installed(self):
        for key, value in [("CFBundleSupportedPlatforms", ["iPhoneOS"]), ("CFBundleIdentifier", "other")]:
            self.commands.clear()
            with self.subTest(key=key), patch.dict(self.info, {key: value}):
                with self.assertRaises(SystemExit):
                    self.invoke("SIM")
                self.assertFalse(any("install" in cmd for cmd in self.commands))

    def test_disconnect_during_build_prevents_install(self):
        self.disconnect = True
        self.platform = "iphoneos"
        self.info["CFBundleSupportedPlatforms"] = ["iPhoneOS"]
        with self.assertRaises(SystemExit):
            self.invoke("PHONE", "--device-type", "device")
        self.assertTrue(any("build" in cmd for cmd in self.commands))
        self.assertFalse(any("install" in cmd for cmd in self.commands))

    def test_device_launch_uses_hardware_udid_and_forwards_flags(self):
        self.platform = "iphoneos"
        self.info["CFBundleSupportedPlatforms"] = ["iPhoneOS"]
        self.invoke("PHONE", "--device-type", "device", "--launch-arg=-sandbox")
        self.assertIn(["xcrun", "devicectl", "device", "install", "app", "--device",
                       "PHONE", str(self.app)], self.commands)
        self.assertEqual(self.commands[-1], ["xcrun", "devicectl", "device", "process", "launch",
                                            "--device", "PHONE", "--terminate-existing",
                                            "org.example.beta", "--", "-sandbox"])

    def test_coredevice_id_is_rejected_before_build(self):
        with self.assertRaises(SystemExit):
            self.invoke("CORE", "--device-type", "device")
        self.assertFalse(any("xcodebuild" in cmd or "install" in cmd for cmd in self.commands))
