"""The real Android screenshot/preview adapter with every ADB operation replaced by a stub."""
import asyncio
import os
import sys
import unittest
from unittest.mock import AsyncMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))
import captures
from tv import TV, TVUnavailable, UnsafeInput
from test_captures import png

HOME = "app.couchtv.launcher/.CaptureActivity"
ONTV = "dev.couchtv.ontv/.CaptureActivity"


class StubTV(TV):
    def __init__(self):
        super().__init__({"id": "one", "name": "Fake TV", "ip": "192.0.2.10"})
        self.adb_ok = True
        self.adb_connect = AsyncMock(side_effect=AssertionError("No TV connection is allowed"))
        self.components = {HOME}
        self.commands = []
        self.data = png()
        self.start_out = "Starting: Intent { cmp=app.couchtv.launcher/.CaptureActivity }"
        self.on_start = None
        self.drop_after_capture = False
        self.start_failure = None
        self.full_name = False

    async def adb(self, *args, timeout=15, binary=False):
        self.commands.append(args)
        if args == ("exec-out", "screencap", "-p"):
            if self.drop_after_capture:
                self.adb_ok = False
            return self.data
        if args[:4] == ("shell", "pm", "resolve-activity", "--brief"):
            component = args[-1]
            if component not in self.components:
                return "No activity found\n"
            if self.full_name:
                package = component.split("/")[0]
                return f"{package}/{package}.CaptureActivity\n"
            return component + "\n"
        if args[:3] == ("shell", "am", "start"):
            if self.on_start:
                self.on_start(args)
            if self.start_failure:
                raise self.start_failure
            return self.start_out
        raise AssertionError("Unexpected stub command")

    def starts(self):
        return [cmd for cmd in self.commands if cmd[:3] == ("shell", "am", "start")]


class AndroidCapturePreviewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.adapter = StubTV()
        self.manager = captures.Captures({"one": self.adapter}, lambda: None)
        self.addAsyncCleanup(self.manager.close)

    async def test_capability_requires_resolved_native_activity_not_just_method_or_package(self):
        self.assertFalse(self.manager.capabilities("one")["preview"])
        await self.manager.prepare("one")
        self.assertTrue(self.manager.capabilities("one")["preview"])
        before = len(self.adapter.commands)
        await self.manager.prepare("one")
        self.assertEqual(len(self.adapter.commands), before)
        self.assertEqual(self.adapter.starts(), [])
        self.adapter.adb_ok = False
        await self.manager.prepare("one")
        self.adapter.adb_ok = True
        await self.manager.prepare("one")
        self.assertTrue(self.manager.capabilities("one")["preview"])
        self.assertGreater(len(self.adapter.commands), before)

    async def test_absent_or_old_native_app_never_claims_preview_or_starts_capture(self):
        self.adapter.components.clear()
        await self.manager.prepare("one")
        self.assertFalse(self.manager.capabilities("one")["preview"])
        with self.assertRaises(captures.CaptureError) as err:
            await self.manager.capture("one", preview_on_tv=True)
        self.assertEqual(err.exception.key, "err_capture_preview_unavailable")
        self.assertFalse(any(cmd[0] == "exec-out" for cmd in self.adapter.commands))
        self.assertEqual(self.adapter.starts(), [])

    async def test_launch_happens_after_validated_snapshot_is_retrievable(self):
        seen = []

        def verify_start(args):
            capture_id = args[-1]
            seen.append(self.manager.image("one", capture_id))

        self.adapter.on_start = verify_start
        result = await self.manager.capture("one", preview_on_tv=True)
        capture_id = result["capture"]["id"]
        self.assertEqual(seen, [self.adapter.data])
        self.assertEqual(self.adapter.starts(), [
            ("shell", "am", "start", "-n", HOME, "--es", "capture_id", capture_id)])
        self.assertEqual(sum(cmd[0] == "exec-out" for cmd in self.adapter.commands), 1)
        commands = self.adapter.commands
        self.assertLess(next(i for i, cmd in enumerate(commands) if cmd[0] == "exec-out"),
                        next(i for i, cmd in enumerate(commands) if cmd[:3] == ("shell", "am", "start")))

    async def test_requester_only_capture_never_probes_or_opens_native_preview(self):
        result = await self.manager.capture("one", preview_on_tv=False)
        self.assertEqual(self.manager.image("one", result["capture"]["id"]), self.adapter.data)
        self.assertEqual(self.adapter.commands, [("exec-out", "screencap", "-p")])

    async def test_on_tv_only_app_is_not_a_viewer_for_the_bridge_image_store(self):
        self.adapter.components = {ONTV}
        await self.manager.prepare("one")
        self.assertFalse(self.manager.capabilities("one")["preview"])
        with self.assertRaises(captures.CaptureError) as err:
            await self.manager.capture("one", preview_on_tv=True)
        self.assertEqual(err.exception.key, "err_capture_preview_unavailable")
        self.assertEqual(self.adapter.starts(), [])
        self.assertFalse(any(ONTV in command for command in self.adapter.commands))
        picture = (await self.manager.capture("one", preview_on_tv=False))["capture"]
        self.assertEqual(self.manager.image("one", picture["id"]), self.adapter.data)

    async def test_full_launcher_component_name_resolves_to_bridge_viewer(self):
        self.adapter.full_name = True
        await self.manager.capture("one", preview_on_tv=True)
        self.assertEqual(self.adapter.starts()[0][4], HOME)

    async def test_invalid_image_never_opens_preview(self):
        self.adapter.data = b"\x89PNG\r\n\x1a\nincomplete"
        with self.assertRaises(captures.CaptureError):
            await self.manager.capture("one", preview_on_tv=True)
        self.assertEqual(self.adapter.starts(), [])
        self.assertIsNone(self.manager.status("one")["capture"])

    async def test_android_launch_error_is_typed_and_does_not_discard_snapshot(self):
        self.adapter.start_out += "\nError: Permission Denial\n"
        with self.assertRaises(TVUnavailable) as err:
            await self.manager.capture("one", preview_on_tv=True)
        self.assertEqual(err.exception.key, "err_capture_preview_failed")
        picture = self.manager.status("one")["capture"]
        self.assertEqual(self.manager.image("one", picture["id"]), self.adapter.data)
        self.assertFalse(self.manager.capabilities("one")["preview"])
        self.assertEqual(len(self.adapter.starts()), 1)

    async def test_transport_launch_error_is_sanitized_and_snapshot_remains_available(self):
        self.adapter.start_failure = RuntimeError("untrusted diagnostic")
        with self.assertRaises(TVUnavailable) as err:
            await self.manager.capture("one", preview_on_tv=True)
        self.assertEqual(err.exception.key, "err_capture_preview_failed")
        self.assertNotIn("untrusted", str(err.exception))
        self.assertIsNotNone(self.manager.status("one")["capture"])

    async def test_link_lost_after_capture_never_reconnects_or_opens_a_window(self):
        self.adapter.drop_after_capture = True
        with self.assertRaises(TVUnavailable) as err:
            await self.manager.capture("one", preview_on_tv=True)
        self.assertEqual(err.exception.key, "err_adb_not_on")
        self.assertEqual(self.adapter.starts(), [])
        self.assertIsNotNone(self.manager.status("one")["capture"])
        self.adapter.adb_connect.assert_not_called()

    async def test_native_app_removed_after_capture_keeps_image_without_fallback_navigation(self):
        original = self.adapter.adb

        async def remove_after_capture(*args, **kw):
            out = await original(*args, **kw)
            if args[0] == "exec-out":
                self.adapter.components.clear()
            return out

        self.adapter.adb = remove_after_capture
        with self.assertRaises(TVUnavailable) as err:
            await self.manager.capture("one", preview_on_tv=True)
        self.assertEqual(err.exception.key, "err_capture_preview_unavailable")
        self.assertEqual(self.adapter.starts(), [])
        self.assertIsNotNone(self.manager.status("one")["capture"])

    async def test_unready_connection_and_invalid_id_never_issue_adb_commands(self):
        self.adapter.adb_ok = False
        await self.manager.prepare("one")
        self.assertFalse(self.manager.capabilities("one")["preview"])
        with self.assertRaises(TVUnavailable):
            await self.adapter.open_capture_preview("valid-capture-id-with-enough-length")
        with self.assertRaises(UnsafeInput) as err:
            await self.adapter.open_capture_preview("not-an-id; anything")
        self.assertEqual(err.exception.key, "err_capture_missing")
        self.assertEqual(self.adapter.commands, [])
        self.adapter.adb_connect.assert_not_called()

    async def test_cancel_during_read_only_preview_discovery_prevents_late_capture(self):
        started, gate = asyncio.Event(), asyncio.Event()

        async def refresh(**kw):
            started.set()
            await gate.wait()

        self.adapter.refresh_capture_preview = refresh
        task = asyncio.create_task(self.manager.capture("one", preview_on_tv=True))
        await started.wait()
        self.manager.cancel("one")
        gate.set()
        with self.assertRaises(captures.CaptureError) as err:
            await task
        self.assertEqual(err.exception.key, "err_capture_cancelled")
        self.assertEqual(self.adapter.commands, [])


if __name__ == "__main__":
    unittest.main()
