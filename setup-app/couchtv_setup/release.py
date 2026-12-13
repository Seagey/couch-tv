"""Getting the TV apps from couch-tv's own GitHub Releases page, and checking them.

Only https://api.github.com/repos/Seagey/couch-tv/releases/latest and the download links it gives
are fetched. When that API says no (it allows an unsigned-in computer 60 looks an hour, and a VPN or a work
network shares one count between many people) the same files come from the direct links instead,
https://github.com/Seagey/couch-tv/releases/download/<tag>/<file>, which have no such limit; the tag is read
from where https://github.com/Seagey/couch-tv/releases/latest sends the browser. Each file is checked twice before it goes near the TV:
- its size and SHA-256 against the "digest" GitHub itself records for every release file, and
- if the release has a SHA256SUMS.txt (scripts/release-checksums.sh makes one), against that too.
Through the direct links GitHub's digest is not there, so SHA256SUMS.txt alone decides: a file with no line in
it, or the wrong one, is never installed.
A file that fails either check is deleted and never installed. Android checks the signature on the
TV as well: a couch-tv app can only be updated by one signed with the same key.

COUCHTV_SETUP_APK_DIR=<folder> uses couch-tv-home.apk and couch-tv-ontv.apk from that folder
instead (your own builds, or for tests). Nothing is checked against GitHub then.
"""
import hashlib
import json
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from . import paths
from .tv import TvError

REPO = "Seagey/couch-tv"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
HOME_APK = "couch-tv-home.apk"
ONTV_APK = "couch-tv-ontv.apk"
SUMS = "SHA256SUMS.txt"
ALLOWED_HOSTS = ("api.github.com", "github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com")
LATEST_PAGE = f"https://github.com/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
LATEST_DOWNLOAD = f"{LATEST_PAGE}/download"
# every file a release carries that this program or the Helper's updater asks for by name; the direct links need
# no listing, but the code below finds a file in a release's "assets", so the direct release lists these
DIRECT_ASSETS = ("couch-tv-home.apk", "couch-tv-ontv.apk", "couch-tv-ontv-watch.apk", "couch-tv-sync.apk", SUMS,
                 "SHA256SUMS-setup.txt", "SHA256SUMS-setup.txt.sig",
                 "couch-tv-Setup-mac-apple-silicon.zip", "couch-tv-Setup-mac-intel.zip",
                 "couch-tv-Setup-windows.zip", "couch-tv-Setup-linux.tar.gz")

BUSY = "GitHub is busy right now. Trying the direct download..."
BUSY_FAILED = ("GitHub is busy right now and the direct download did not work either. "
               "Wait a few minutes, then try again.")
BLOCKED = ("A VPN, antivirus or work network is blocking GitHub's secure connection. "
           "Switch the VPN off or try another network.")
OFFLINE = "Could not reach GitHub to get couch-tv. Is this computer online?"
_RATE = {"until": 0.0}
_KEPT = {"at": -1e9, "rel": None}   # the newest release as last found, kept ten minutes: one run asks GitHub once, however many TVs and files
KEEP_S = 600     # while this is in the future the API is not asked again (it said it is busy)


def _context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _open(url, timeout=30):
    host = urllib.request.urlparse(url).hostname or ""
    if not url.startswith("https://") or not any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS):
        raise TvError("The download link did not point at GitHub, so it was not used.", "bad_url")
    req = urllib.request.Request(url, headers={"User-Agent": "couch-tv-setup",
                                               "Accept": "application/vnd.github+json, application/octet-stream"})
    return urllib.request.urlopen(req, timeout=timeout, context=_context())


def _cause(e):
    """What went wrong, in one word: "tls" (a certificate or secure-connection error: a VPN, antivirus or work
    network in the middle), "rate" (GitHub's limit for one address: 429, or 403 with no looks left), or "offline"
    (anything else: no network, a timeout, a plain error page)."""
    seen = set()
    while isinstance(e, BaseException) and id(e) not in seen:
        seen.add(id(e))
        if isinstance(e, ssl.SSLError) or isinstance(e, ssl.CertificateError):
            return "tls"
        if isinstance(e, urllib.error.HTTPError):
            h = e.headers
            left = h.get("X-RateLimit-Remaining") if h else None
            if e.code == 429 or (e.code == 403 and (left == "0" or (h and h.get("Retry-After")))):
                return "rate"
        e = getattr(e, "reason", None) if isinstance(e, urllib.error.URLError) else (e.__cause__ or e.__context__)
    return "offline"


def _note_rate_limit(e):
    """Remembers that the API is busy, until the time GitHub gave (between a minute and an hour)."""
    wait = 3600
    try:
        h = e.headers
        if h.get("Retry-After"):
            wait = int(h["Retry-After"])
        elif h.get("X-RateLimit-Reset"):
            wait = int(h["X-RateLimit-Reset"]) - int(time.time())
    except (AttributeError, ValueError, TypeError):
        pass
    _RATE["until"] = time.time() + min(3600, max(60, wait))


def network_error(e, words=OFFLINE, code="offline"):
    """The TvError that says honestly what stopped a GitHub download: the VPN words for a secure-connection
    error, GitHub's busy words for the rate limit, else `words`."""
    cause = _cause(e)
    if cause == "tls":
        return TvError(BLOCKED, "tls_blocked")
    if cause == "rate":
        return TvError(BUSY_FAILED, "rate_limited")
    return TvError(words, code)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _latest_tag():
    """The newest release's tag (v0.13.35) from where github.com/.../releases/latest sends the browser; None when
    it does not say. Only the Location header is read, no page."""
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=_context()))
    req = urllib.request.Request(LATEST_PAGE, headers={"User-Agent": "couch-tv-setup"})
    try:
        opener.open(req, timeout=20).close()
        return None
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308):
            raise
        where = urllib.parse.urljoin(LATEST_PAGE, e.headers.get("Location") or "")
    host = urllib.parse.urlparse(where).hostname or ""
    m = re.search(r"/releases/tag/(v\d+\.\d+\.\d+)$", urllib.parse.urlparse(where).path)
    return m.group(1) if m and host in ("github.com", "www.github.com") else None


def direct_release():
    """The newest release without the API: the same shape latest() gives, built from the direct links. No size or
    GitHub digest is known, so SHA256SUMS.txt alone checks a file (get() requires its line)."""
    tag = _latest_tag()
    base = f"{DOWNLOAD}/{tag}" if tag else LATEST_DOWNLOAD
    return {"tag_name": tag or "latest", "direct": True,
            "assets": [{"name": n, "browser_download_url": f"{base}/{n}"} for n in DIRECT_ASSETS]}


def latest(say=None):
    """The newest release: the API's own answer, or, when the API is busy (60 looks an hour for one address), blocked
    or fails, the same thing built from the direct links. `say` is told in plain words when it changes route.
    Raises a TvError that names the real cause (busy, a VPN or antivirus in the way, or no internet)."""
    if _KEPT["rel"] is not None and time.time() - _KEPT["at"] < KEEP_S:
        return _KEPT["rel"]
    rel = _look(say)
    _KEPT.update(at=time.time(), rel=rel)
    return rel


def _look(say):
    api_error = None
    if time.time() >= _RATE["until"]:
        try:
            with _open(LATEST) as r:
                return json.load(r)
        except (urllib.error.URLError, OSError, ValueError) as e:
            api_error = e
            if _cause(e) == "rate":
                _note_rate_limit(e)
    else:
        api_error = urllib.error.HTTPError(LATEST, 429, "busy", {}, None)
    if _cause(api_error) == "rate" and say:
        say(BUSY)
    try:
        return direct_release()
    except (urllib.error.URLError, OSError, ValueError) as e:
        causes = {_cause(api_error), _cause(e)}
        if "tls" in causes:
            raise TvError(BLOCKED, "tls_blocked") from e
        if "rate" in causes:
            raise TvError(BUSY_FAILED, "rate_limited") from e
        raise TvError(OFFLINE, "offline") from e


def _sums(release):
    asset = next((a for a in release.get("assets", []) if a.get("name") == SUMS), None)
    if not asset:
        return {}
    try:
        with _open(asset["browser_download_url"]) as r:
            text = r.read(65536).decode(errors="replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise network_error(e) from e
    except (urllib.error.URLError, OSError) as e:
        raise network_error(e) from e
    return parse_sums(text)


def parse_sums(text):
    """SHA256SUMS.txt (sha256sum's own format, "<64 hex>  <name>", a "*" before the name in binary
    mode) as {name: sha}. Lines that are not exactly that are skipped; a name listed twice with two
    different sums is dropped, so it can never be checked against the wrong one."""
    out, clash = {}, set()
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            continue
        name, sha = parts[1].lstrip("*"), parts[0].lower()
        if name in out and out[name] != sha:
            clash.add(name)
        out[name] = sha
    for name in clash:
        out.pop(name, None)
    return out


def expected(digest, sums_sha):
    """The SHA-256 a release file must have, from GitHub's own digest ("sha256:<hex>") and its line in
    SHA256SUMS.txt. The SHA256SUMS.txt line is required (the release script always makes one); when
    GitHub's digest is there too, both must agree. Returns (sha, how it was checked) or raises."""
    digest = (digest or "").lower()
    gh = digest.split(":", 1)[1] if digest.startswith("sha256:") else None
    if gh and not re.fullmatch(r"[0-9a-f]{64}", gh):
        gh = None
    if not sums_sha:
        raise TvError("The release has no SHA256SUMS.txt line for this file, so it was not installed.", "no_checksum")
    if gh and gh != sums_sha:
        raise TvError("The release's two checksums disagree, so nothing was installed. Please tell us on GitHub.", "checksum")
    return sums_sha, "SHA256SUMS.txt" + (" and GitHub checksum" if gh else "")


def verify(path, want):
    """True when the file at path has exactly this SHA-256."""
    return sha256(path) == (want or "").lower()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def get(name, progress=lambda f, msg=None: None, release=None):
    """Downloads one release file (cached by version) and checks it. Returns {"path", "version", "sha256"}."""
    own = os.environ.get("COUCHTV_SETUP_APK_DIR")
    if own:
        path = os.path.join(own, name)
        if not os.path.isfile(path):
            raise TvError(f"COUCHTV_SETUP_APK_DIR has no {name}.", "no_asset")
        return {"path": path, "version": "your own build", "sha256": sha256(path), "checked": "not checked (your own build)"}
    rel = release or latest(say=lambda m: progress(0.0, m))
    asset = next((a for a in rel.get("assets", []) if a.get("name") == name), None)
    if not asset:
        raise TvError(f"The newest Couch TV release has no {name}.", "no_asset")
    want, how = expected(asset.get("digest"), _sums(rel).get(name))
    tag = rel.get("tag_name", "latest")
    safe_tag = "".join(c for c in tag if c.isalnum() or c in ".-_") or "latest"
    dest = paths.cache() / f"{safe_tag}-{name}"
    if dest.is_file() and (not asset.get("size") or dest.stat().st_size == asset["size"]) and verify(dest, want):
        return {"path": str(dest), "version": tag, "sha256": want, "checked": how}
    part = dest.with_name(dest.name + ".part")
    try:
        with _open(asset["browser_download_url"], timeout=60) as r, open(part, "wb") as f:
            total, got = int(asset.get("size") or 0), 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if total:
                    progress(min(1.0, got / total), "Downloading " + ("Couch TV" if "home" in name else "the phone remote app") + f" ({tag})")
    except urllib.error.HTTPError as e:
        part.unlink(missing_ok=True)
        if e.code == 404:
            raise TvError(f"The newest Couch TV release has no {name}.", "no_asset") from e
        raise network_error(e, "The download stopped part way. Check the internet and try again.") from e
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        raise network_error(e, "The download stopped part way. Check the internet and try again.") from e
    if asset.get("size") and part.stat().st_size != asset["size"]:
        part.unlink()
        raise TvError("The download was cut short. Try again.", "short")
    if not verify(part, want):
        part.unlink()
        raise TvError("The downloaded file did not match the release's checksum, so it was deleted and nothing "
                      "was installed. Try again; if it happens twice, tell us on GitHub.", "checksum")
    part.replace(dest)
    return {"path": str(dest), "version": tag, "sha256": want, "checked": how}
