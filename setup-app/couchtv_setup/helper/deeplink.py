"""couchtv://helper/on: the Couch TV account page's "Turn on extra features" link.

Studio side (documented here, Studio is not changed): the /account button is a plain link to
`couchtv://helper/on`. Mac and Windows register the couchtv:// scheme with this app already (Setup's
Info.plist and linkin.register_windows), so the link opens Couch TV Setup on its "Add extra features"
screen. Linux and any computer where the link does nothing: the page shows the steps and the same
"Add extra features" choice appears the next time Setup is opened.

couchtv://smart (or couchtv-setup://smart), with an optional ?kind=ha|airtouch|hue|pool|matter: the account page's
and the designer's "Add air con, lights, pool or Home Assistant" link, for a person whose TVs are already set up. It opens
Setup straight on the Smart home step (no TV search, nothing installed on a TV). Same schemes, same registration, same
hand to a running Setup as couchtv://helper/on.
"""
import urllib.parse

ACTIONS = ("on",)


def parse(url):
    """"on" for couchtv://helper/on (or couchtv-setup://helper/on), else None."""
    try:
        u = urllib.parse.urlsplit(str(url or "").strip())
    except ValueError:
        return None
    if u.scheme.lower() not in ("couchtv", "couchtv-setup") or u.netloc.lower() != "helper":
        return None
    action = u.path.strip("/").lower()
    return action if action in ACTIONS else None


def find(argv):
    for a in argv[1:]:
        if parse(a):
            return parse(a)
    return None


SMART_KINDS = ("ha", "airtouch", "hue", "pool", "matter")


def parse_smart(url):
    """The card to open for couchtv://smart (or couchtv-setup://smart, with or without ?kind=): one of SMART_KINDS, or ""
    for the Smart home step itself. None when it is not a Smart home link. A kind that is not known is ignored (the step opens)."""
    try:
        u = urllib.parse.urlsplit(str(url or "").strip())
    except ValueError:
        return None
    if u.scheme.lower() not in ("couchtv", "couchtv-setup") or u.netloc.lower() != "smart" or u.path.strip("/"):
        return None
    kind = (urllib.parse.parse_qs(u.query).get("kind") or [""])[0].strip().lower()
    return kind if kind in SMART_KINDS else ""


def find_smart(argv):
    """The first Smart home link in the arguments: its card ("" for none), or None when there is no such link."""
    for a in argv[1:]:
        k = parse_smart(a)
        if k is not None:
            return k
    return None
