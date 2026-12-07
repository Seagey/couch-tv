#!/usr/bin/env python3
"""Repeatable local suites and guarded official-Android-image journeys, not TV certification."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
MAX_REPORT_BYTES = 64 * 1024


def read_report(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_REPORT_BYTES + 1)
    if len(raw) > MAX_REPORT_BYTES:
        raise ValueError("The compatibility report exceeds 64 KiB.")
    sys.path.insert(0, str(ROOT / "setup-app"))
    from couchtv_setup.compatibility import validate_report
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ValueError("The report is not valid UTF JSON.") from None
    return validate_report(value)


def outcome(code, text, kind):
    ran = re.search(r"Ran (\d+) tests?\b", text)
    tests = int(ran.group(1)) if ran else None
    missing = re.search(r"ModuleNotFoundError:|Cannot find (?:module|package)|Executable doesn't exist", text)
    skipped = re.search(r"(?im)^\s*SKIP(?:PED)?\b|^OK \(skipped=\d+\)|\bskipped=[1-9]\d*", text)
    if missing:
        status, reason = "BLOCKED", "missing_dependency"
    elif code != 0:
        status, reason = "FAIL", "test_failed"
    elif skipped:
        status, reason = "BLOCKED", "required_checks_skipped"
    elif kind == "python" and (tests is None or tests == 0):
        status, reason = "BLOCKED", "no_tests_counted"
    else:
        status, reason = "PASS", "completed"
    return {"status": status, "reason": reason, "tests": tests, "executed_suites": 1 if tests != 0 else 0}


def test_env():
    env = dict(os.environ, TZ="UTC", PYTHONUTF8="1", COUCHTV_SETUP_NO_BROWSER="1", COUCHTV_SETUP_NO_HELPER_START="1")
    env["COUCHTV_PLAYWRIGHT"] = str(ROOT / "tests")
    # Existing tests accept either the package directory or its parent manifest.
    env["COUCHTV_JSQR"] = str(ROOT / "tests" / "node_modules" / "jsqr")
    env["PLAYWRIGHT_DIR"] = str(ROOT / "tests" / "node_modules")
    env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / "build" / "playwright"))
    return env


def run_suite(name, command, kind, output, timeout, env=None):
    """Keep raw output local; only fixed reasons enter the shareable summary."""
    psutil = None
    if os.name == "nt":
        try:
            import psutil
        except ImportError:
            return {"name": name, "status": "BLOCKED", "reason": "missing_psutil", "tests": None, "executed_suites": 0}
    logfile = Path(output) / (re.sub(r"[^a-zA-Z0-9._-]", "_", name) + ".log")
    children, process, stopped = {}, None, None
    started = time.monotonic()
    try:
        with logfile.open("wb") as stream:
            process = subprocess.Popen(command, cwd=ROOT, env=env or test_env(), stdin=subprocess.DEVNULL,
                                       stdout=stream, stderr=subprocess.STDOUT, start_new_session=os.name != "nt")
            owner = psutil.Process(process.pid) if psutil else None
            while process.poll() is None:
                if owner:
                    try:
                        for child in owner.children(recursive=True):
                            children[(child.pid, child.create_time())] = child
                    except psutil.NoSuchProcess:
                        pass
                if time.monotonic() - started >= timeout:
                    stopped = "timeout"
                    break
                time.sleep(0.05)
    except FileNotFoundError:
        stopped = "missing_tool"
    except OSError:
        stopped = "launch_failed"
    except KeyboardInterrupt:
        stopped = "interrupted"
    finally:
        if process:
            if os.name != "nt":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                for child in reversed(list(children.values())):
                    try:
                        child.kill()  # psutil checks PID creation time before killing.
                    except psutil.NoSuchProcess:
                        pass
                if process.poll() is None:
                    process.kill()
            process.wait()
    if stopped:
        result = {"status": "BLOCKED", "reason": stopped, "tests": None, "executed_suites": int(process is not None)}
    else:
        text = logfile.read_text(encoding="utf-8", errors="replace")
        result = outcome(process.returncode, text, kind)
    return dict(result, name=name, seconds=round(time.monotonic() - started, 2))


def local_inventory():
    suites = []
    for folder in (ROOT / "tests", ROOT / "setup-app" / "tests"):
        for path in sorted(folder.glob("test_*.py")):
            suites.append({"name": path.relative_to(ROOT).as_posix(), "kind": "python",
                           "command": [sys.executable, "-m", "unittest", "discover", "-s", str(folder), "-p", path.name, "-v"],
                           "evidence": "desktop-browser" if path.name == "test_ui.py" else "fixture"})
    for extension in ("js", "mjs"):
        for path in sorted((ROOT / "tests").glob("test_*." + extension)):
            browser = re.search(r"\b(?:chromium|firefox|webkit)\.launch\(", path.read_text(encoding="utf-8"))
            suites.append({"name": path.relative_to(ROOT).as_posix(), "kind": "node",
                           "command": ["node", str(path)], "evidence": "desktop-browser" if browser else "fixture"})
    return suites


def rollup(suites, discovered):
    statuses = [s["status"] for s in suites]
    if "FAIL" in statuses:
        return "FAIL"
    if not statuses or len(statuses) != discovered or any(s != "PASS" for s in statuses):
        return "BLOCKED"
    return "PASS"


def check_emulator_target(serial, base, qemu):
    url = urlsplit(base)
    if not re.fullmatch(r"emulator-(?:5554|5556|5558|5560|5590)", serial):
        raise ValueError("Select an explicitly supported local emulator serial, never a TV address.")
    if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost") or url.username or url.password
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("The emulator API must be a plain local loopback URL.")
    if qemu.strip() != "1":
        raise ValueError("The selected target did not identify itself as an emulator.")


def android_suites(args, output):
    serial, base = args.serial or "", "http://127.0.0.1:15400"
    check_emulator_target(serial, base, "1")  # Syntax check before even a read.
    adb = shutil.which(args.adb)
    if not adb:
        raise ValueError("Missing adb. Install the official Android SDK and accept its terms yourself.")
    for path in (args.home_apk, args.ontv_apk):
        if not path or not Path(path).is_file():
            raise ValueError("Supply both locally built --home-apk and --ontv-apk.")
    def call(*words):
        return subprocess.check_output([adb, "-s", serial, *words], text=True, timeout=30).strip()
    qemu = call("shell", "getprop", "ro.kernel.qemu") or call("shell", "getprop", "ro.boot.qemu")
    check_emulator_target(serial, base, qemu)
    if "feature:android.software.leanback" not in call("shell", "pm", "list", "features"):
        raise ValueError("The selected emulator does not declare Android TV's Leanback feature.")
    runtime = {k: call("shell", "getprop", prop) for k, prop in (
        ("sdk", "ro.build.version.sdk"), ("image", "ro.build.fingerprint"))}
    runtime["artifacts"] = {}
    for name, path in (("home", args.home_apk), ("ontv", args.ontv_apk)):
        with Path(path).open("rb") as stream:
            runtime["artifacts"][name] = hashlib.file_digest(stream, "sha256").hexdigest()
    (output / "android-runtime.json").write_text(json.dumps(runtime, indent=2), encoding="utf-8")
    yield {"name": "android/setup", "kind": "command", "evidence": "android-emulator",
           "command": [sys.executable, str(ROOT / "setup-app" / "tests" / "emulator_check.py"),
                       "--port", str(int(serial.split("-")[1]) + 1), "--install", "--apk", str(Path(args.home_apk).resolve())]}
    call("install", "-r", str(Path(args.ontv_apk).resolve()))
    port = call("forward", "tcp:0", "tcp:5400")
    if not port.isdecimal():
        raise ValueError("ADB did not allocate a local forwarding port.")
    env = dict(test_env(), SERIAL=serial, ADB=adb, BASE=f"http://127.0.0.1:{port}",
               COUCHTV_TEST_OUTPUT=str(output / "on-tv"))
    try:
        yield {"name": "android/on-tv", "kind": "node", "evidence": "android-emulator", "env": env,
               "command": ["node", str(ROOT / "on-tv" / "scripts" / "emulator-test.mjs")]}
    finally:
        call("forward", "--remove", "tcp:" + port)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    validate = sub.add_parser("validate-report", help="Validate a local report without connecting to anything")
    validate.add_argument("path", type=Path)
    run = sub.add_parser("run", help="Run required suites for one lane; this is not full PR readiness")
    run.add_argument("--lane", choices=("local", "android"), default="local")
    run.add_argument("--output", required=True, type=Path)
    run.add_argument("--timeout", type=float, default=600, help="Deadline per suite in seconds")
    run.add_argument("--serial")
    run.add_argument("--adb", default="adb")
    run.add_argument("--home-apk", type=Path)
    run.add_argument("--ontv-apk", type=Path)
    args = parser.parse_args(argv)
    if args.action == "validate-report":
        try:
            read_report(args.path)
        except ValueError as error:
            print(f"FAIL: {error}")
            return 1
        except (OSError, RecursionError):
            print("FAIL: the report cannot be read or exceeds the parser's nesting limit.")
            return 1
        print("PASS: valid compatibility report data. This does not certify the TV.")
        return 0
    if not 0 < args.timeout <= 3600:
        parser.error("--timeout must be greater than zero and at most 3600 seconds")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        parser.error("--output must be an empty directory so earlier evidence is preserved")
    metadata_error = False
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=5).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, timeout=5).strip())
    except (OSError, subprocess.SubprocessError):
        revision, dirty = None, None
        metadata_error = True
    results = {"v": 1, "lane": args.lane, "revision": revision, "dirty": dirty, "status": "BLOCKED", "suites": [],
               "not_claimed": ["retail firmware", "hardware performance", "other lanes", "full PR readiness"]}
    def save():
        results["status"] = rollup(results["suites"], results["discovered_suites"])
        pending = output / "results.json.part"
        try:
            pending.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
            pending.replace(output / "results.json")
        except OSError:
            if not any(row["name"] == "checkpoint" for row in results["suites"]):
                results["suites"].append({"name": "checkpoint", "status": "BLOCKED",
                                          "reason": "checkpoint_write_failed", "executed_suites": 0, "tests": None})
            results["status"] = rollup(results["suites"], results["discovered_suites"])
            try:
                pending.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
            except OSError:
                print("BLOCKED: Cannot write results.json or its recovery checkpoint.", file=sys.stderr)
            else:
                print("BLOCKED: Cannot update results.json; the latest checkpoint is results.json.part.", file=sys.stderr)
    suites = local_inventory() if args.lane == "local" else android_suites(args, output)
    results["discovered_suites"] = len(suites) if isinstance(suites, list) else 2
    if metadata_error:
        results["suites"].append({"name": "revision", "status": "BLOCKED", "reason": "git_metadata_unavailable",
                                  "executed_suites": 0, "tests": None})
        print("BLOCKED: Git revision and working-tree state could not be read.", file=sys.stderr)
    save()
    try:
        for suite in suites:
            result = run_suite(suite["name"], suite["command"], suite["kind"], output, args.timeout, suite.get("env"))
            result["evidence"] = suite["evidence"]
            results["suites"].append(result)
            save()
            print(f"{result['status']:7} {result['name']}: {result['reason']}", flush=True)
            if result["reason"] == "interrupted":
                break
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        results["suites"].append({"name": args.lane + "/prerequisites", "status": "BLOCKED",
                                  "reason": "prerequisite_or_transport_failed", "executed_suites": 0, "tests": None})
        detail = str(error) if isinstance(error, ValueError) else "A required tool or transport failed. Check the lane prerequisites."
        print(f"BLOCKED: {detail}", file=sys.stderr)
    finally:
        if hasattr(suites, "close"):
            try:
                suites.close()
            except (OSError, subprocess.SubprocessError):
                results["suites"].append({"name": "android/cleanup", "status": "BLOCKED",
                                          "reason": "forward_cleanup_failed", "executed_suites": 0, "tests": None})
        save()
    print(f"{results['status']}: {len(results['suites'])} suite results. Raw logs are local, not safe to publish.")
    return 0 if results["status"] == "PASS" else 1 if results["status"] == "FAIL" else 2


if __name__ == "__main__":
    sys.exit(main())
