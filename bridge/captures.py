"""Temporary, TV-scoped screenshots. Images and image-only credentials never leave RAM."""
import asyncio
import hmac
import io
import secrets
import time
import warnings
from dataclasses import dataclass
from urllib.parse import urlencode

LIFETIME = 15 * 60
ARM_LIFETIME = 120
CAPTURE_TIMEOUT = 30
MAX_BYTES = 16 * 1024 * 1024
MAX_DIMENSION = 8192
MAX_PIXELS = 16 * 1024 * 1024


class CaptureError(Exception):
    def __init__(self, status, message, key):
        super().__init__(message)
        self.status, self.key = status, key


def png_dimensions(data):
    if not isinstance(data, bytes) or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise CaptureError(503, "The TV did not return a PNG picture.", "err_capture_invalid_png")
    if len(data) > MAX_BYTES:
        raise CaptureError(413, "The screenshot is too large.", "err_capture_too_large")
    from PIL import Image, UnidentifiedImageError

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as img:
                w, h = img.size
                if max(w, h) > MAX_DIMENSION or w * h > MAX_PIXELS:
                    raise CaptureError(413, "The screenshot dimensions are too large.", "err_capture_too_large")
                if img.format != "PNG" or getattr(img, "n_frames", 1) != 1:
                    raise ValueError("not a single PNG")
                img.verify()
            with Image.open(io.BytesIO(data)) as img:
                img.load()
        return w, h
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise CaptureError(413, "The screenshot dimensions are too large.", "err_capture_too_large") from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise CaptureError(503, "The TV returned an incomplete PNG picture.", "err_capture_invalid_png") from None


@dataclass(frozen=True)
class _Picture:
    id: str
    nonce: str
    data: bytes
    width: int
    height: int
    created_at: int
    expires_at: int
    deadline: float


@dataclass
class _Slot:
    picture: _Picture | None = None
    expiry: object = None
    armed: dict | None = None
    arm_deadline: float = 0
    arm_expiry: object = None
    countdown: object = None
    inflight: asyncio.Task | None = None
    background: asyncio.Task | None = None
    generation: int = 0
    error: CaptureError | None = None


class Captures:
    def __init__(self, adapters, base_url, *, monotonic=time.monotonic, wall_time=time.time, loop=None):
        self.adapters, self.base_url = adapters, base_url
        self.monotonic, self.wall_time, self.loop = monotonic, wall_time, loop
        self._slots = {}
        self._closed = False

    def _later(self, seconds, fn, *args):
        return (self.loop or asyncio.get_running_loop()).call_later(seconds, fn, *args)

    def _slot(self, tv_id):
        if self._closed:
            raise CaptureError(503, "Screenshot service has stopped.", "err_capture_unready")
        if tv_id not in self.adapters:
            raise CaptureError(404, "TV not found.", "err_unknown_tv")
        slot = self._slots.setdefault(tv_id, _Slot())
        if slot.picture and self.monotonic() >= slot.picture.deadline:
            self._expire(tv_id, slot.picture.id)
        if slot.armed and self.monotonic() >= slot.arm_deadline:
            self._stop_work(slot)
        return slot

    @staticmethod
    def _cancel_handle(slot, name):
        handle = getattr(slot, name)
        if handle:
            handle.cancel()
            setattr(slot, name, None)

    def _stop_work(self, slot):
        slot.generation += 1
        for name in ("countdown", "arm_expiry"):
            self._cancel_handle(slot, name)
        slot.armed = None
        try:
            current = asyncio.current_task()
        except RuntimeError:
            current = None
        for task in (slot.inflight, slot.background):
            if task and task is not current and not task.done():
                task.cancel()

    def _expire(self, tv_id, capture_id):
        slot = self._slots.get(tv_id)
        if slot and slot.picture and slot.picture.id == capture_id:
            slot.picture = None
            self._cancel_handle(slot, "expiry")
            self._stop_work(slot)

    def capabilities(self, tv_id):
        adapter = self.adapters[tv_id]
        supported = getattr(adapter, "screenshot_supported", False) is True
        ready = supported and getattr(adapter, "adb_ok", False) is True
        # Adapters with a different authorized transport may report readiness explicitly.
        if supported and hasattr(adapter, "screenshot_ready"):
            ready = adapter.screenshot_ready is True
        reason = None if ready else (
            "The TV's existing screenshot connection is not ready." if supported
            else "This TV connection does not support screenshots.")
        preview = getattr(adapter, "capture_preview", None)
        if preview is None:
            preview = callable(getattr(adapter, "open_capture_preview", None))
        return {"supported": supported, "ready": ready, "reason": reason,
                "shortcuts": supported and getattr(adapter, "capture_shortcuts", False) is True,
                "preview": supported and preview is True}

    async def prepare(self, tv_id, *, force=False):
        slot = self._slot(tv_id)
        generation = slot.generation
        refresh = getattr(self.adapters[tv_id], "refresh_capture_preview", None)
        if callable(refresh):
            await refresh(force=force)
        if force and (self._closed or slot.generation != generation):
            raise CaptureError(409, "Screenshot cancelled.", "err_capture_cancelled")

    def _require_ready(self, tv_id, preview):
        caps = self.capabilities(tv_id)
        if not caps["supported"]:
            raise CaptureError(409, caps["reason"], "err_capture_unsupported")
        if not caps["ready"]:
            raise CaptureError(503, caps["reason"], "err_capture_unready")
        if preview and not caps["preview"]:
            raise CaptureError(409, "TV preview is not available on this connection.", "err_capture_preview_unavailable")

    def _metadata(self, tv_id, picture, owner):
        out = {k: getattr(picture, k) for k in ("id", "created_at", "expires_at", "width", "height")}
        out["mime"] = "image/png"
        if owner:
            base = self.base_url()
            out["share_url"] = (base.rstrip("/") + "/capture#" + urlencode(
                {"capture": picture.id, "share": picture.nonce, "tv": tv_id})) if base else None
        return out

    def status(self, tv_id):
        slot = self._slot(tv_id)
        return {"capabilities": self.capabilities(tv_id),
                "capture": self._metadata(tv_id, slot.picture, True) if slot.picture else None,
                "armed": dict(slot.armed) if slot.armed else None,
                "last_error": str(slot.error) if slot.error else None,
                "last_error_key": slot.error.key if slot.error else None}

    def _picture(self, tv_id, capture_id):
        picture = self._slot(tv_id).picture
        if not picture or picture.id != capture_id:
            raise CaptureError(404, "Screenshot expired or was deleted.", "err_capture_missing")
        return picture

    def authorize(self, tv_id, capture_id, nonce):
        picture = self._picture(tv_id, capture_id)
        if not hmac.compare_digest(str(nonce).encode(), picture.nonce.encode()):
            raise CaptureError(401, "Invalid screenshot link.", "err_capture_unauthorized")

    def metadata(self, tv_id, capture_id, *, owner=True):
        return self._metadata(tv_id, self._picture(tv_id, capture_id), owner)

    def image(self, tv_id, capture_id):
        return self._picture(tv_id, capture_id).data

    @staticmethod
    def _replacement(slot, replace):
        if (slot.picture and replace != slot.picture.id) or (not slot.picture and replace is not None):
            raise CaptureError(409, "Confirm replacement of the current screenshot.", "err_capture_replace_required")

    @staticmethod
    def _require_arm(slot, arm_id):
        if arm_id is None:
            return
        if not isinstance(arm_id, str) or not 1 <= len(arm_id) <= 128:
            raise CaptureError(400, "arm_id must be a non-empty string.", "err_capture_cancelled")
        if not slot.armed or slot.armed["id"] != arm_id:
            raise CaptureError(409, "Screenshot cancelled.", "err_capture_cancelled")

    async def capture(self, tv_id, *, replace=None, preview_on_tv=False, arm_id: str | None = None):
        slot = self._slot(tv_id)
        self._require_arm(slot, arm_id)
        if preview_on_tv:
            await self.prepare(tv_id, force=True)
        slot = self._slot(tv_id)
        self._require_arm(slot, arm_id)
        self._require_ready(tv_id, preview_on_tv)
        if slot.inflight and not slot.inflight.done():
            raise CaptureError(409, "A screenshot is already being taken.", "err_capture_busy")
        self._replacement(slot, replace)
        for name in ("countdown", "arm_expiry"):
            self._cancel_handle(slot, name)
        slot.armed, slot.error = None, None
        task = asyncio.create_task(self._take(tv_id, slot, preview_on_tv, slot.generation))
        slot.inflight = task
        try:
            await task
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            raise CaptureError(409, "Screenshot cancelled.", "err_capture_cancelled") from None
        finally:
            if slot.inflight is task:
                slot.inflight = None
        return self.status(tv_id)

    async def _take(self, tv_id, slot, preview, generation):
        try:
            data = await asyncio.wait_for(self.adapters[tv_id].screenshot(), CAPTURE_TIMEOUT)
            w, h = await asyncio.to_thread(png_dimensions, data)
        except TimeoutError:
            raise CaptureError(503, "The TV did not finish its screenshot in time.", "err_capture_timeout") from None
        if self._closed or slot.generation != generation:
            raise CaptureError(409, "Screenshot cancelled.", "err_capture_cancelled")
        now = self.wall_time()
        picture = _Picture(secrets.token_urlsafe(24), secrets.token_urlsafe(32), data, w, h,
                           int(now * 1000), int((now + LIFETIME) * 1000), self.monotonic() + LIFETIME)
        self._cancel_handle(slot, "expiry")
        slot.picture = picture
        slot.expiry = self._later(LIFETIME, self._expire, tv_id, picture.id)
        if preview and callable(getattr(self.adapters[tv_id], "open_capture_preview", None)):
            await self.adapters[tv_id].open_capture_preview(picture.id)

    def arm(self, tv_id, *, countdown=0, replace=None, preview_on_tv=False):
        slot = self._slot(tv_id)
        self._require_ready(tv_id, preview_on_tv)
        if type(countdown) is not int or countdown not in (0, 10):
            raise CaptureError(400, "Countdown must be 0 or 10 seconds.", "err_capture_countdown")
        if slot.inflight and not slot.inflight.done():
            raise CaptureError(409, "A screenshot is already being taken.", "err_capture_busy")
        self._replacement(slot, replace)
        self._stop_work(slot)
        slot.error = None
        now = int(self.wall_time() * 1000)
        slot.armed = {"id": secrets.token_urlsafe(24), "expires_at": now + ARM_LIFETIME * 1000,
                      "due_at": now + countdown * 1000 if countdown else None,
                      "preview_on_tv": preview_on_tv}
        slot.arm_deadline = self.monotonic() + ARM_LIFETIME
        armed = slot.armed
        slot.arm_expiry = self._later(ARM_LIFETIME, self._stop_work, slot)
        if countdown:
            slot.countdown = self._later(countdown, self._countdown, tv_id, armed, replace, preview_on_tv)
        return self.status(tv_id)

    def _countdown(self, tv_id, armed, replace, preview):
        if self._closed:
            return
        slot = self._slot(tv_id)
        if slot.armed is not armed or self.monotonic() >= slot.arm_deadline:
            return
        slot.background = asyncio.create_task(self._countdown_capture(tv_id, armed, replace, preview))

    async def _countdown_capture(self, tv_id, armed, replace, preview):
        slot = self._slots[tv_id]
        try:
            if slot.armed is not armed or self.monotonic() >= slot.arm_deadline:
                return
            await self.capture(tv_id, replace=replace, preview_on_tv=preview, arm_id=armed["id"])
        except CaptureError as exc:
            slot.error = exc
            self._stop_work(slot)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            # Keep typed transport errors, never arbitrary exception text or screenshot content.
            slot.error = CaptureError(503, "The TV could not take a screenshot.",
                                      getattr(exc, "key", None) or "err_capture_failed")
            self._stop_work(slot)
        finally:
            if slot.background is asyncio.current_task():
                slot.background = None

    def cancel(self, tv_id):
        slot = self._slot(tv_id)
        self._stop_work(slot)
        slot.error = None
        return self.status(tv_id)

    def finish(self, tv_id, capture_id):
        self._picture(tv_id, capture_id)
        self._expire(tv_id, capture_id)

    async def close(self):
        tasks = [task for s in self._slots.values() for task in (s.inflight, s.background)
                 if task and not task.done()]
        for slot in self._slots.values():
            self._stop_work(slot)
            self._cancel_handle(slot, "expiry")
            slot.picture, slot.error = None, None
        self._closed = True
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._slots.clear()
