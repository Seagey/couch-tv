"""Device finding for Setup's "Connect everything" step. See INTEGRATE.md."""
from .finder import scan, public, SERVICES, ORDER  # noqa: F401
from .connect import connect, public_result  # noqa: F401
from .account import from_account  # noqa: F401


def everything(account=None, timeout_s=6, **kw):
    """Account items first-class plus what the Wi-Fi scan found: one list for the page (address kept local)."""
    return scan(timeout_s, **kw) + from_account(account)
