"""Links to a background copy go to the main window (3 Dec 2026, owner test: "This application can't be opened -600").

On a Mac the helper and the bridge run from the same app bundle as the main window, so macOS hands a couchtv:// link
to whichever copy is running, usually the helper, which has no window and no handler: -600. Two fixes together:
- the helper answers the link itself (an Apple event handler on the Mac) and starts a new main copy with the link as
  its argument, which is exactly what a link does when nothing is running;
- the bridge (a child of the helper) has no menu and no event loop and so, as far as macOS is concerned, is not an app that takes links;
  this was not proven on a real Mac, which is why the helper answers links itself (above) and the website asks a running Setup to open a
  step over 127.0.0.1 (direct.py /v1/open) before it tries couchtv:// at all.

`forward` is the part every platform can use and the tests run; `install_mac_handler` needs the Mac libraries the helper
already ships (rumps brings pyobjc) and says False without them.
"""
import subprocess
import sys

SCHEMES = ("couchtv", "couchtv-setup")


def is_link(url):
    s = str(url or "").strip().lower()
    return len(s) < 2000 and any(s.startswith(x + "://") for x in SCHEMES) and not any(c in s for c in "\r\n\x00")


def main_command(url, frozen=None, exe=None):
    """The program and arguments that open the main window on this link."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    exe = exe or sys.executable
    return [exe, url] if frozen else [exe, "-m", "couchtv_setup", url]


def forward(url, popen=None, frozen=None, exe=None):
    """Starts a main copy with this link. True when it was started. Anything that is not a Couch TV link is dropped."""
    url = str(url or "").strip()
    if not is_link(url):
        return False
    try:
        (popen or subprocess.Popen)(main_command(url, frozen, exe), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        return True
    except OSError:
        return False


def install_mac_handler(on_url):
    """Asks macOS to give this process the couchtv:// links it is sent (the 'GURL' Apple event). False when this is not
    a Mac or the libraries are missing."""
    if sys.platform != "darwin":
        return False
    try:
        import objc
        from Foundation import NSAppleEventManager, NSObject
    except Exception:
        return False

    class Handler(NSObject):
        def handleURLEvent_withReplyEvent_(self, event, _reply):
            try:
                # keyDirectObject is '----'; the URL is that descriptor's string value
                url = event.paramDescriptorForKeyword_(0x2D2D2D2D).stringValue()
            except Exception:
                url = None
            if url:
                try:
                    on_url(str(url))
                except Exception:
                    pass

    try:
        h = Handler.alloc().init()
        NSAppleEventManager.sharedAppleEventManager().setEventHandler_andSelector_forEventClass_andEventID_(
            h, objc.selector(h.handleURLEvent_withReplyEvent_, signature=b"v@:@@"), 0x4755524C, 0x4755524C)   # 'GURL' 'GURL'
    except Exception:
        return False
    _KEEP.append(h)   # the manager does not keep it alive
    return True


_KEEP = []
