"""Opt-in helper to push photos to TVs whose document picker is the placeholder stub (#101).

ONLY acts when Android's image picker resolves to `com.android.tv.frameworkpackagestubs`.
Refuses to run on every other TV and never touches any home, setup, or launcher package.

Usage:
  TV_IP=<tv ip> python3 tv-home/tools/import-photos.py [--dry-run] photo1.jpg [photo2.png ...]
  TV_IP=<tv ip> python3 tv-home/tools/import-photos.py --restore
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Callable

STUB_PKG = "com.android.tv.frameworkpackagestubs"
REMOTE_DIR = "/sdcard/Download/couch-tv-import"
ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
STATE_FILE = Path(__file__).resolve().parent / ".import-photos-state.json"
TVADB_PY = Path(__file__).resolve().parent / "tvadb.py"

IMAGE_MAGIC = (
    b"\xff\xd8\xff",       # JPEG
    b"\x89PNG\r\n\x1a\n",  # PNG
)


def is_valid_image(path: Path) -> bool:
    """True only when path is a regular file with an allowed extension and image magic bytes."""
    if not path.is_file():
        return False
    if path.suffix.lower() not in ALLOWED_EXTS:
        return False
    if not SAFE_NAME_RE.match(path.name):
        return False
    head = path.read_bytes()[:12]
    if any(head.startswith(m) for m in IMAGE_MAGIC):
        return True
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return True
    return False


def make_tvadb_runner(dry_run: bool = False) -> Callable[..., str]:
    """Return a callable runner(*args) that invokes tvadb.py (or prints in dry-run mode)."""
    def run(*args: str) -> str:
        cmd = [sys.executable, str(TVADB_PY), *args]
        if dry_run:
            print("[dry-run]", " ".join(shlex.quote(c) for c in cmd))
            return ""
        res = subprocess.run(cmd, check=True, text=True, capture_output=True)
        return res.stdout
    return run


def stub_is_picker(run: Callable[..., str]) -> bool:
    """Verify the document/image picker resolves to the known placeholder stub package."""
    out = run(
        "shell",
        "cmd package resolve-activity --brief -a android.intent.action.OPEN_DOCUMENT -t 'image/*'",
    )
    if STUB_PKG in out:
        return True
    out2 = run(
        "shell",
        "cmd package resolve-activity --brief -a android.intent.action.GET_CONTENT -t 'image/*'",
    )
    return STUB_PKG in out2


def stub_enabled_state(run: Callable[..., str]) -> str:
    """Return 'enabled' or 'disabled' for STUB_PKG based on `pm list packages -d`."""
    out = run("shell", "pm list packages -d")
    for line in out.splitlines():
        if line.strip() == f"package:{STUB_PKG}":
            return "disabled"
    return "enabled"


def restore_stub(
    run: Callable[..., str],
    state_file: Path = STATE_FILE,
    dry_run: bool = False,
) -> None:
    """Restore STUB_PKG to the state recorded in state_file, then remove state_file."""
    if not state_file.is_file():
        return
    data = json.loads(state_file.read_text(encoding="utf-8"))
    orig = data.get("original_state", "enabled")
    if orig == "enabled":
        run("shell", f"pm enable {STUB_PKG}")
    if not dry_run:
        state_file.unlink(missing_ok=True)


def import_photos(
    photos: list[Path],
    run: Callable[..., str],
    state_file: Path = STATE_FILE,
    dry_run: bool = False,
    pause: Callable[[], None] | None = None,
) -> list[str]:
    """Validate images, briefly disable the placeholder stub, push & verify, then restore."""
    if not photos:
        raise ValueError("No photo files provided.")
    bad = [str(p) for p in photos if not is_valid_image(p)]
    if bad:
        raise ValueError(f"Rejected non-image or unsafe file name(s): {', '.join(bad)}")

    if not dry_run and not stub_is_picker(run):
        raise RuntimeError(
            f"Refusing to run: the TV's image picker does not resolve to {STUB_PKG}."
        )

    orig_state = "enabled" if dry_run else stub_enabled_state(run)
    if not dry_run:
        state_file.write_text(
            json.dumps({"package": STUB_PKG, "original_state": orig_state}),
            encoding="utf-8",
        )

    pushed: list[str] = []
    try:
        run("shell", f"mkdir -p {shlex.quote(REMOTE_DIR)}")
        for p in photos:
            remote_path = f"{REMOTE_DIR}/{p.name}"
            run("put", str(p), remote_path)
            if not dry_run:
                expected = p.stat().st_size
                size_out = run("shell", f"wc -c < {shlex.quote(remote_path)}").strip()
                actual = int(size_out) if size_out.isdigit() else -1
                if actual != expected:
                    raise RuntimeError(
                        f"Size mismatch for {p.name}: expected {expected} bytes, got {actual}."
                    )
            pushed.append(remote_path)

        if orig_state == "enabled":
            run("shell", f"pm disable-user --user 0 {STUB_PKG}")

        if pause is not None:
            pause()
    finally:
        for remote_path in pushed:
            try:
                run("shell", f"rm -f {shlex.quote(remote_path)}")
            except Exception:
                pass
        if orig_state == "enabled":
            run("shell", f"pm enable {STUB_PKG}")
        if not dry_run and state_file.is_file():
            state_file.unlink(missing_ok=True)

    return pushed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Push photos to a TV whose picker is the frameworkpackagestubs placeholder (#101)."
    )
    parser.add_argument("photos", nargs="*", help="Image files (.jpg, .jpeg, .png, .webp)")
    parser.add_argument("--dry-run", action="store_true", help="Print commands without touching the TV")
    parser.add_argument("--restore", action="store_true", help="Restore the stub from a previous run")
    args = parser.parse_args(argv)

    run = make_tvadb_runner(dry_run=args.dry_run)
    if args.restore:
        restore_stub(run, dry_run=args.dry_run)
        return 0

    if not os.environ.get("TV_IP") and not args.dry_run:
        print("import-photos: set TV_IP to the TV's address.", file=sys.stderr)
        return 1

    def wait_user() -> None:
        if args.dry_run:
            return
        print(f"Photos copied to {REMOTE_DIR}. Pick them in Couch TV, then press Enter to clean up and restore...")
        try:
            input()
        except EOFError:
            pass

    try:
        import_photos([Path(p) for p in args.photos], run, dry_run=args.dry_run, pause=wait_user)
    except KeyboardInterrupt:
        print("\nInterrupted; stub restored and temp files cleaned up.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"import-photos: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
