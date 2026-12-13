"""Local compatibility evidence, including build labels, never firmware contents."""
import datetime
import re

from . import __version__
from .tvprofile import mem_mb

READS = {
    "maker": "getprop ro.product.manufacturer",
    "model": "getprop ro.product.model",
    "android": "getprop ro.build.version.release",
    "sdk": "getprop ro.build.version.sdk",
    "firmware": "getprop ro.build.display.id",
    "fire_os": "getprop ro.build.version.fireos",
    "size": "wm size",
    "density": "wm density",
    "memory": "cat /proc/meminfo",
    "webview": "dumpsys webviewupdate | grep -m1 'Current WebView package'",
    "role": "cmd role help",
    "home": "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME",
    "home_version": "dumpsys package app.couchtv.launcher | grep -m1 versionName",
    "ontv_version": "dumpsys package dev.couchtv.ontv | grep -m1 versionName",
}
SOURCES = {k: k for k in ("maker", "model", "android", "sdk", "firmware", "fire_os",
                          "density", "webview", "home_version", "ontv_version")}
SOURCES.update(physical_size="size", render_size="size", memory_mb="memory",
               home_role_api="role", platform="platform_evidence")
STATUSES = {"observed", "inferred", "unknown", "unavailable", "error"}
REASONS = {
    "unknown": {"not_reported", "invalid_value"},
    "unavailable": {"permission_denied", "unsupported"},
    "error": {"read_failed"},
}
TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()+/-]{0,95}")
VERSION = re.compile(r"[0-9][A-Za-z0-9._+-]{0,39}")


def _valid_value(key, value):
    if key in ("sdk", "density", "memory_mb"):
        high = {"sdk": 99, "density": 2000, "memory_mb": 65536}[key]
        return type(value) is int and 0 < value <= high
    if key == "home_role_api":
        return type(value) is bool
    if not isinstance(value, str):
        return False
    if key == "platform":
        return value in ("Android TV", "Google TV", "Fire OS")
    if key in ("physical_size", "render_size"):
        return bool(re.fullmatch(r"[1-9]\d{2,4}x[1-9]\d{2,4}", value))
    if key in ("android", "fire_os", "webview", "home_version", "ontv_version"):
        return bool(VERSION.fullmatch(value))
    # These are model/build labels, never addresses, links, or arbitrary free text.
    return bool(TEXT.fullmatch(value)) and not re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", value)


def _field(key, value=None, status="observed", reason=None):
    if reason is None and (value is None or value == ""):
        status, value, reason = "unknown", None, "not_reported"
    elif reason is None and not _valid_value(key, value):
        status, value, reason = "unknown", None, "invalid_value"
    out = {"value": value, "status": status, "source": SOURCES[key]}
    if reason:
        out["reason"] = reason
    return out


def validate_report(value):
    """Validate data only; reports cannot add commands, fields, or executable tests."""
    if not isinstance(value, dict) or set(value) != {"format", "v", "day", "collector", "fields", "complete"}:
        raise ValueError("Not a Couch TV compatibility report.")
    if value["format"] != "couch-tv-compatibility" or type(value["v"]) is not int or value["v"] != 1:
        raise ValueError("This compatibility report version is not supported.")
    day = value["day"]
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("The collection day is invalid.")
    try:
        datetime.date.fromisoformat(day)
    except ValueError:
        raise ValueError("The collection day is invalid.") from None
    if not isinstance(value["collector"], str) or not VERSION.fullmatch(value["collector"]):
        raise ValueError("The collector version is invalid.")
    fields = value["fields"]
    if not isinstance(fields, dict) or set(fields) != set(SOURCES):
        raise ValueError("The compatibility fields are invalid.")
    for key, item in fields.items():
        if not isinstance(item, dict):
            raise ValueError(f"{key}: expected a field with provenance.")
        status = item.get("status")
        known = status in ("observed", "inferred")
        keys = {"value", "status", "source"} if known else {"value", "status", "source", "reason"}
        if set(item) != keys or not isinstance(status, str) or status not in STATUSES or item.get("source") != SOURCES[key]:
            raise ValueError(f"{key}: invalid status or source.")
        if known:
            if not _valid_value(key, item["value"]):
                raise ValueError(f"{key}: invalid value.")
        elif item["value"] is not None or not isinstance(item["reason"], str) or item["reason"] not in REASONS[status]:
            raise ValueError(f"{key}: unavailable values need a safe reason.")
    complete = all(f["status"] in ("observed", "inferred") for f in fields.values())
    if type(value["complete"]) is not bool or value["complete"] != complete:
        raise ValueError("The completeness summary disagrees with the fields.")
    return value


def collect(tv, facts=None):
    """Use the existing connection once per read, without reconnecting or trusting cached private facts."""
    from adb_shell import exceptions as adb_errors
    from .tv import TvError

    failed = (OSError, TvError, adb_errors.AdbCommandFailureException, adb_errors.AdbConnectionError,
              adb_errors.AdbTimeoutError, adb_errors.TcpTimeoutException, adb_errors.DeviceAuthError,
              adb_errors.InvalidChecksumError, adb_errors.InvalidCommandError, adb_errors.InvalidResponseError)
    answers, problems = {}, {}
    for source, command in READS.items():
        try:
            text = tv.ask(command, timeout_s=5).strip()
        except failed:
            problems[source] = ("error", "read_failed")
            continue
        if re.search(r"permission denied|permission denial|securityexception|not allowed", text, re.I):
            problems[source] = ("unavailable", "permission_denied")
        elif re.search(r"unknown command|not found|can't find service|not supported", text, re.I):
            problems[source] = ("unavailable", "unsupported")
        else:
            answers[source] = text

    def field(key, value):
        problem = problems.get(SOURCES[key])
        return _field(key, status=problem[0], reason=problem[1]) if problem else _field(key, value)

    fields = {k: field(k, answers.get(k)) for k in ("maker", "model", "android", "firmware", "fire_os")}
    sdk = answers.get("sdk", "")
    fields["sdk"] = field("sdk", int(sdk) if sdk.isdecimal() and len(sdk) <= 2 else sdk)
    fields["memory_mb"] = field("memory_mb", mem_mb(answers.get("memory", "")))
    size = dict(re.findall(r"(Physical|Override) size:\s*(\d+x\d+)", answers.get("size", "")))
    fields["physical_size"] = field("physical_size", size.get("Physical"))
    fields["render_size"] = field("render_size", size.get("Override") or size.get("Physical"))
    density = re.findall(r"(?:Physical|Override) density:\s*(\d+)", answers.get("density", ""))
    fields["density"] = field("density", int(density[-1]) if density else None)
    webview = re.search(r"Current WebView package \(name, version\):\s*\([^,]+,\s*([^)]+)\)",
                        answers.get("webview", ""))
    fields["webview"] = field("webview", webview.group(1).strip() if webview else None)
    for key in ("home_version", "ontv_version"):
        match = re.search(r"versionName=(\S+)", answers.get(key, ""))
        fields[key] = field(key, match.group(1) if match else None)
    role = answers.get("role", "")
    fields["home_role_api"] = field("home_role_api", "add-role-holder" in role if role else None)
    home = answers.get("home", "").splitlines()
    home = home[-1] if home else ""
    platform = None
    if fields["fire_os"]["status"] == "observed":
        platform = "Fire OS"
    elif fields["sdk"]["status"] == "observed":
        if fields["maker"]["value"] == "Amazon":
            platform = "Fire OS"
        elif home.startswith("com.google.android.apps.tv.launcherx/"):
            platform = "Google TV"
        elif home.startswith("com.google.android.tvlauncher/"):
            platform = "Android TV"
    fields["platform"] = _field("platform", platform, status="inferred")
    return validate_report({
        "format": "couch-tv-compatibility", "v": 1,
        "day": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
        "collector": __version__, "fields": fields,
        "complete": all(f["status"] in ("observed", "inferred") for f in fields.values()),
    })
