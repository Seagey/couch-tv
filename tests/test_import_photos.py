"""Unit tests for tv-home/tools/import-photos.py against a fake ADB runner (#101)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

MOD_PATH = Path(__file__).resolve().parent.parent / "tv-home/tools/import-photos.py"
SPEC = importlib.util.spec_from_file_location("import_photos", MOD_PATH)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class FakeAdb:
    def __init__(self, stub_picker=True, size_map=None, stub_disabled=False):
        self.calls = []
        self.stub_picker = stub_picker
        self.size_map = size_map or {}
        self.stub_disabled = stub_disabled

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == "shell":
            cmd = args[1]
            if "resolve-activity" in cmd:
                return f"{mod.STUB_PKG}/.StubActivity\n" if self.stub_picker else "com.android.documentsui/.Picker\n"
            if "pm list packages -d" in cmd:
                return f"package:{mod.STUB_PKG}\n" if self.stub_disabled else ""
            if cmd.startswith("wc -c < "):
                for name, sz in self.size_map.items():
                    if name in cmd:
                        return f"{sz}\n"
                return "0\n"
        return ""


class ImportPhotosTests(unittest.TestCase):
    def _make_jpg(self, d: Path, name: str = "pic.jpg", extra: bytes = b"12345") -> Path:
        p = d / name
        p.write_bytes(b"\xff\xd8\xff\xe0" + extra)
        return p

    def test_valid_image_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            jpg = self._make_jpg(d)
            png = d / "a.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\nxxxx")
            webp = d / "b.webp"
            webp.write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
            fake = d / "evil.jpg"
            fake.write_bytes(b"not an image")
            bad_ext = d / "doc.txt"
            bad_ext.write_bytes(b"\xff\xd8\xff\xe0xxxx")
            bad_name = self._make_jpg(d, "bad name;.jpg")

            self.assertTrue(mod.is_valid_image(jpg))
            self.assertTrue(mod.is_valid_image(png))
            self.assertTrue(mod.is_valid_image(webp))
            self.assertFalse(mod.is_valid_image(fake))
            self.assertFalse(mod.is_valid_image(bad_ext))
            self.assertFalse(mod.is_valid_image(bad_name))

    def test_refuses_when_picker_is_not_stub(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            jpg = self._make_jpg(d)
            state = d / "state.json"
            adb = FakeAdb(stub_picker=False)
            with self.assertRaises(RuntimeError):
                mod.import_photos([jpg], adb, state_file=state)
            self.assertFalse(any("disable-user" in " ".join(c) for c in adb.calls))
            self.assertFalse(state.exists())

    def test_happy_path_pushes_verifies_cleans_and_restores(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            jpg = self._make_jpg(d)
            state = d / "state.json"
            adb = FakeAdb(stub_picker=True, size_map={"pic.jpg": jpg.stat().st_size})
            pushed = mod.import_photos([jpg], adb, state_file=state, pause=lambda: None)
            self.assertEqual(pushed, [f"{mod.REMOTE_DIR}/pic.jpg"])
            cmds = [" ".join(c) for c in adb.calls]
            self.assertTrue(any(f"pm disable-user --user 0 {mod.STUB_PKG}" in c for c in cmds))
            self.assertTrue(any(f"rm -f {mod.REMOTE_DIR}/pic.jpg" in c for c in cmds))
            self.assertTrue(any(f"pm enable {mod.STUB_PKG}" in c for c in cmds))
            self.assertFalse(state.exists())

    def test_restores_and_cleans_on_size_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            jpg = self._make_jpg(d)
            state = d / "state.json"
            adb = FakeAdb(stub_picker=True, size_map={"pic.jpg": 1})
            with self.assertRaises(RuntimeError):
                mod.import_photos([jpg], adb, state_file=state)
            cmds = [" ".join(c) for c in adb.calls]
            self.assertTrue(any(f"pm enable {mod.STUB_PKG}" in c for c in cmds))
            self.assertFalse(state.exists())

    def test_dry_run_skips_state_file_and_picker_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            jpg = self._make_jpg(d)
            state = d / "state.json"
            adb = FakeAdb(stub_picker=False)
            pushed = mod.import_photos([jpg], adb, state_file=state, dry_run=True)
            self.assertEqual(pushed, [f"{mod.REMOTE_DIR}/pic.jpg"])
            self.assertFalse(state.exists())


if __name__ == "__main__":
    unittest.main()
