"""Temporary capture lifecycle with fake TVs, a controlled host clock, and no TV transport."""
import asyncio
import io
import os
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))
import captures


def png(color="red", size=(12, 8)):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


class FakeTV:
    screenshot_supported = True
    adb_ok = True

    def __init__(self, color="red"):
        self.data = png(color)
        self.calls = 0
        self.gate = None
        self.started = asyncio.Event()
        self.failure = None

    async def screenshot(self):
        self.calls += 1
        self.started.set()
        if self.gate:
            await self.gate.wait()
        if self.failure:
            raise self.failure
        return self.data


class Clock:
    class Handle:
        def __init__(self, when, fn, args):
            self.when, self.fn, self.args, self.cancelled = when, fn, args, False

        def cancel(self):
            self.cancelled = True

    def __init__(self):
        self.now, self.wall, self.handles = 100.0, 1700000000.0, []

    def call_later(self, delay, fn, *args):
        h = self.Handle(self.now + delay, fn, args)
        self.handles.append(h)
        return h

    async def advance(self, seconds):
        end = self.now + seconds
        while True:
            due = [h for h in self.handles if not h.cancelled and h.when <= end]
            if not due:
                break
            h = min(due, key=lambda x: x.when)
            self.wall += h.when - self.now
            self.now, h.cancelled = h.when, True
            h.fn(*h.args)
            await asyncio.sleep(0)
        self.wall += end - self.now
        self.now = end
        await asyncio.sleep(0)


class CaptureLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = Clock()
        self.tv, self.other = FakeTV(), FakeTV("blue")
        self.manager = captures.Captures(
            {"one": self.tv, "two": self.other}, lambda: "http://192.168.1.20:5400",
            monotonic=lambda: self.clock.now, wall_time=lambda: self.clock.wall, loop=self.clock)
        self.addAsyncCleanup(self.manager.close)

    async def take(self, **kw):
        return (await self.manager.capture("one", **kw))["capture"]

    async def wait_capture(self):
        # Await the real host task, not a wall-clock sleep or a live connection.
        slot = self.manager._slots["one"]
        task = slot.background or slot.inflight
        if task:
            await task

    async def test_snapshot_is_immutable_and_reads_do_not_capture_or_extend_lifetime(self):
        picture = await self.take()
        self.assertEqual((picture["width"], picture["height"], picture["mime"]), (12, 8, "image/png"))
        self.assertEqual(picture["expires_at"] - picture["created_at"], 900000)
        fragment = parse_qs(urlsplit(picture["share_url"]).fragment)
        self.assertEqual(fragment["tv"], ["one"])
        self.manager.authorize("one", picture["id"], fragment["share"][0])
        self.tv.data = png("green")
        before = self.manager.image("one", picture["id"])
        await self.clock.advance(30)
        self.assertEqual(before, self.manager.image("one", picture["id"]))
        self.assertEqual(self.manager.metadata("one", picture["id"])["expires_at"], picture["expires_at"])
        self.assertEqual(self.tv.calls, 1)
        self.assertNotIn("share_url", self.manager.metadata("one", picture["id"], owner=False))

    async def test_finish_revokes_only_that_id_and_restart_forgets_images(self):
        picture = await self.take()
        nonce = parse_qs(urlsplit(picture["share_url"]).fragment)["share"][0]
        self.manager.finish("one", picture["id"])
        for operation in (lambda: self.manager.image("one", picture["id"]),
                          lambda: self.manager.authorize("one", picture["id"], nonce)):
            with self.assertRaises(captures.CaptureError) as err:
                operation()
            self.assertEqual(err.exception.status, 404)
        self.assertIsNone(self.manager.status("one")["capture"])
        new = captures.Captures({"one": self.tv}, lambda: None)
        self.addAsyncCleanup(new.close)
        self.assertIsNone(new.status("one")["capture"])

    async def test_expiry_uses_monotonic_time_not_wall_clock_and_cancels_arm(self):
        picture = await self.take()
        self.manager.arm("one", replace=picture["id"])
        self.clock.wall += 5000000
        await self.clock.advance(899)
        self.assertEqual(self.manager.image("one", picture["id"]), self.tv.data)
        await self.clock.advance(1)
        with self.assertRaises(captures.CaptureError) as err:
            self.manager.image("one", picture["id"])
        self.assertEqual(err.exception.status, 404)
        self.assertIsNone(self.manager.status("one")["armed"])

    async def test_expiry_is_checked_even_if_event_loop_timer_was_delayed(self):
        picture = await self.take()
        self.clock.now += 900
        with self.assertRaises(captures.CaptureError):
            self.manager.image("one", picture["id"])

    async def test_replacement_requires_exact_confirmation_and_old_finish_cannot_delete_new(self):
        first = await self.take()
        for replacement in (None, "not-current"):
            with self.assertRaises(captures.CaptureError) as err:
                await self.take(replace=replacement)
            self.assertEqual(err.exception.status, 409)
        self.assertEqual(self.tv.calls, 1)
        second = await self.take(replace=first["id"])
        self.assertNotEqual(first["id"], second["id"])
        with self.assertRaises(captures.CaptureError) as err:
            self.manager.finish("one", first["id"])
        self.assertEqual(err.exception.status, 404)
        self.assertEqual(self.manager.image("one", second["id"]), self.tv.data)

    async def test_failed_or_invalid_replacement_keeps_old_picture_and_nonce(self):
        picture = await self.take()
        data = self.tv.data
        nonce = parse_qs(urlsplit(picture["share_url"]).fragment)["share"][0]
        for invalid in (b"not png", data[:-15], data[:40] + b"bad crc" + data[47:]):
            self.tv.data = invalid
            with self.assertRaises(captures.CaptureError) as err:
                await self.take(replace=picture["id"])
            self.assertEqual(err.exception.status, 503)
            self.assertEqual(self.manager.image("one", picture["id"]), data)
            self.manager.authorize("one", picture["id"], nonce)

    async def test_authorization_never_grants_another_image_or_tv(self):
        first = await self.take()
        nonce = parse_qs(urlsplit(first["share_url"]).fragment)["share"][0]
        with self.assertRaises(captures.CaptureError) as err:
            self.manager.authorize("one", first["id"], "wrong")
        self.assertEqual(err.exception.status, 401)
        with self.assertRaises(captures.CaptureError):
            self.manager.authorize("two", first["id"], nonce)
        second = await self.take(replace=first["id"])
        with self.assertRaises(captures.CaptureError) as err:
            self.manager.authorize("one", second["id"], nonce)
        self.assertEqual(err.exception.status, 401)

    async def test_serializes_one_tv_but_not_other_tvs_and_retains_old_until_success(self):
        first = await self.take()
        old_data = self.tv.data
        self.tv.data, self.tv.gate = png("green"), asyncio.Event()
        self.tv.started.clear()
        task = asyncio.create_task(self.take(replace=first["id"]))
        await self.tv.started.wait()
        self.assertEqual(self.manager.image("one", first["id"]), old_data)
        with self.assertRaises(captures.CaptureError) as err:
            await self.take(replace=first["id"])
        self.assertEqual(err.exception.key, "err_capture_busy")
        other = (await self.manager.capture("two"))["capture"]
        self.assertEqual(self.manager.image("two", other["id"]), self.other.data)
        self.tv.gate.set()
        await task

    async def test_size_dimensions_and_decoded_pixel_limits_preserve_old(self):
        picture = await self.take()
        for constant, value, data in (
                ("MAX_BYTES", 10, self.tv.data),
                ("MAX_DIMENSION", 10, self.tv.data),
                ("MAX_PIXELS", 20, self.tv.data)):
            self.tv.data = data
            with patch.object(captures, constant, value):
                with self.assertRaises(captures.CaptureError) as err:
                    await self.take(replace=picture["id"])
            self.assertEqual(err.exception.status, 413)
            self.assertEqual(self.manager.metadata("one", picture["id"])["id"], picture["id"])

    async def test_adapter_capabilities_distinguish_unsupported_from_unready_without_connecting(self):
        self.tv.screenshot_supported = False
        with self.assertRaises(captures.CaptureError) as err:
            await self.take()
        self.assertEqual(err.exception.status, 409)
        self.tv.screenshot_supported, self.tv.adb_ok = True, False
        self.assertFalse(self.manager.status("one")["capabilities"]["ready"])
        with self.assertRaises(captures.CaptureError) as err:
            await self.take()
        self.assertEqual(err.exception.status, 503)
        self.assertEqual(self.tv.calls, 0)

    async def test_host_countdown_fires_once_without_browser_and_preview_follows_capture(self):
        seen = []

        async def preview(capture_id):
            seen.append(self.manager.image("one", capture_id))

        self.tv.open_capture_preview = preview
        status = self.manager.arm("one", countdown=10, preview_on_tv=True)
        self.assertEqual(status["armed"]["due_at"] - int(self.clock.wall * 1000), 10000)
        await self.clock.advance(9)
        self.assertEqual(self.tv.calls, 0)
        await self.clock.advance(1)
        await self.wait_capture()
        self.assertEqual(seen, [self.tv.data])
        self.assertEqual(self.tv.calls, 1)
        self.assertIsNone(self.manager.status("one")["armed"])

    async def test_arm_without_countdown_does_not_capture_and_expires_after_two_minutes(self):
        status = self.manager.arm("one")
        self.assertIsNone(status["armed"]["due_at"])
        await self.clock.advance(120)
        self.assertIsNone(self.manager.status("one")["armed"])
        self.assertEqual(self.tv.calls, 0)
        for invalid in (True, 1, 10.0, -1):
            with self.assertRaises(captures.CaptureError):
                self.manager.arm("one", countdown=invalid)

    async def test_cancelled_arm_id_cannot_start_capture_or_preview_discovery(self):
        arm_id = self.manager.arm("one")["armed"]["id"]
        refreshes = []

        async def refresh(**kw):
            refreshes.append(kw)

        self.tv.refresh_capture_preview = refresh
        self.manager.cancel("one")
        with self.assertRaises(captures.CaptureError) as err:
            await self.take(arm_id=arm_id, preview_on_tv=True)
        self.assertEqual(err.exception.key, "err_capture_cancelled")
        self.assertEqual((self.tv.calls, refreshes), (0, []))

    async def test_immediate_rearm_changes_id_and_replaced_or_expired_arm_cannot_capture(self):
        first = self.manager.arm("one")["armed"]
        second = self.manager.arm("one")["armed"]
        self.assertEqual(first["expires_at"], second["expires_at"])
        self.assertNotEqual(first["id"], second["id"])
        with self.assertRaises(captures.CaptureError) as err:
            await self.take(arm_id=first["id"])
        self.assertEqual(err.exception.key, "err_capture_cancelled")
        self.assertEqual(self.manager.status("one")["armed"]["id"], second["id"])
        await self.clock.advance(120)
        with self.assertRaises(captures.CaptureError) as err:
            await self.take(arm_id=second["id"])
        self.assertEqual(err.exception.key, "err_capture_cancelled")
        self.assertEqual(self.tv.calls, 0)
        await self.take()
        self.assertEqual(self.tv.calls, 1)

    async def test_arm_id_is_consumed_before_snapshot_starts_and_cannot_be_replayed(self):
        arm_id = self.manager.arm("one")["armed"]["id"]
        self.tv.gate = asyncio.Event()
        task = asyncio.create_task(self.take(arm_id=arm_id))
        await self.tv.started.wait()
        self.assertIsNone(self.manager.status("one")["armed"])
        with self.assertRaises(captures.CaptureError) as err:
            await self.take(arm_id=arm_id)
        self.assertEqual(err.exception.key, "err_capture_cancelled")
        self.assertEqual(self.tv.calls, 1)
        self.tv.gate.set()
        await task

    async def test_cancel_or_finish_or_shutdown_prevents_late_countdown_capture(self):
        first = await self.take()
        for operation in ("cancel", "finish", "close"):
            self.manager.arm("one", countdown=10, replace=first["id"])
            if operation == "cancel":
                self.manager.cancel("one")
            elif operation == "finish":
                self.manager.finish("one", first["id"])
                first = await self.take()
            else:
                await self.manager.close()
            count = self.tv.calls
            await self.clock.advance(120)
            self.assertEqual(self.tv.calls, count)
        self.assertTrue(all(h.cancelled for h in self.clock.handles))

    async def test_cancel_stops_inflight_capture_and_keeps_old(self):
        first = await self.take()
        self.tv.gate = asyncio.Event()
        self.tv.started.clear()
        task = asyncio.create_task(self.take(replace=first["id"]))
        await self.tv.started.wait()
        self.manager.cancel("one")
        with self.assertRaises(captures.CaptureError) as err:
            await task
        self.assertEqual(err.exception.key, "err_capture_cancelled")
        self.assertEqual(self.manager.metadata("one", first["id"])["id"], first["id"])

    async def test_direct_capture_supersedes_queued_countdown_without_cancelling_itself(self):
        self.manager.arm("one", countdown=10)
        handle = self.manager._slots["one"].countdown
        handle.fn(*handle.args)
        picture = await self.take()
        await asyncio.sleep(0)
        self.assertEqual(self.manager.metadata("one", picture["id"])["id"], picture["id"])
        self.assertEqual(self.tv.calls, 1)

    async def test_cancel_queued_callback_and_arm_timeout_prevent_late_work(self):
        self.manager.arm("one", countdown=10)
        handle = self.manager._slots["one"].countdown
        handle.fn(*handle.args)
        self.manager.cancel("one")
        await asyncio.sleep(0)
        self.assertEqual(self.tv.calls, 0)
        self.manager.arm("one", countdown=10)
        handle = self.manager._slots["one"].countdown
        self.clock.now += 120
        handle.fn(*handle.args)
        await asyncio.sleep(0)
        self.assertEqual(self.tv.calls, 0)

    async def test_slow_capture_times_out_and_background_transport_failure_is_typed(self):
        self.tv.gate = asyncio.Event()
        with patch.object(captures, "CAPTURE_TIMEOUT", 0.001):
            with self.assertRaises(captures.CaptureError) as err:
                await self.take()
        self.assertEqual(err.exception.key, "err_capture_timeout")
        self.tv.gate = None
        self.tv.failure = RuntimeError("untrusted detail not to log")
        self.manager.arm("one", countdown=10)
        await self.clock.advance(10)
        await self.wait_capture()
        status = self.manager.status("one")
        self.assertTrue(status["capabilities"]["ready"])
        self.assertIsNone(status["capture"])
        self.assertIsNone(status["armed"])
        self.assertEqual(status["last_error_key"], "err_capture_failed")
        self.assertIsInstance(status["last_error"], str)
        self.assertNotIn("untrusted", status["last_error"])
        self.tv.failure = None
        recovered = await self.manager.capture("one")
        self.assertIsNotNone(recovered["capture"])
        self.assertIsNone(recovered["last_error"])
        self.assertIsNone(recovered["last_error_key"])

    async def test_failed_countdown_replacement_retains_image_link_and_original_expiry(self):
        picture = await self.take()
        data = self.tv.data
        nonce = parse_qs(urlsplit(picture["share_url"]).fragment)["share"][0]
        self.tv.data = b"incomplete png"
        self.manager.arm("one", countdown=10, replace=picture["id"])
        await self.clock.advance(10)
        await self.wait_capture()

        status = self.manager.status("one")
        self.assertTrue(status["capabilities"]["ready"])
        self.assertIsNone(status["armed"])
        self.assertEqual(status["last_error_key"], "err_capture_invalid_png")
        self.assertIsInstance(status["last_error"], str)
        self.assertEqual(status["capture"]["id"], picture["id"])
        self.assertEqual(status["capture"]["expires_at"], picture["expires_at"])
        self.assertTrue(status["capture"]["share_url"] == picture["share_url"], "The retained link changed")
        self.manager.authorize("one", picture["id"], nonce)
        self.assertTrue(self.manager.image("one", picture["id"]) == data, "The retained image changed")

        armed = self.manager.arm("one", replace=picture["id"])
        self.assertIsNone(armed["last_error"])
        self.assertIsNone(armed["last_error_key"])
        await self.clock.advance(889)
        self.manager.authorize("one", picture["id"], nonce)
        await self.clock.advance(1)
        with self.assertRaises(captures.CaptureError) as err:
            self.manager.image("one", picture["id"])
        self.assertEqual(err.exception.status, 404)

    async def test_status_still_rejects_unknown_tv_and_closed_host(self):
        with self.assertRaises(captures.CaptureError) as err:
            self.manager.status("unknown")
        self.assertEqual((err.exception.status, err.exception.key), (404, "err_unknown_tv"))
        await self.manager.close()
        with self.assertRaises(captures.CaptureError) as err:
            self.manager.status("one")
        self.assertEqual((err.exception.status, err.exception.key), (503, "err_capture_unready"))

    async def test_old_expiry_callback_does_not_delete_replacement(self):
        first = await self.take()
        old_handle = self.manager._slots["one"].expiry
        second = await self.take(replace=first["id"])
        old_handle.fn(*old_handle.args)
        self.assertEqual(self.manager.metadata("one", second["id"])["id"], second["id"])


if __name__ == "__main__":
    unittest.main()
