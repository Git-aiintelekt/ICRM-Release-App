"""The code emailed to a new account's address: it proves the address is theirs before they choose a password.

Kept in the cache (memory, one process: see CLAUDE.md), only as a keyed hash; a restart just means asking for a new code.
"""
import hashlib
import hmac
import secrets

from django.conf import settings
from django.core.cache import caches

cache = caches["security"]

TTL_SECONDS = 600  # a code works for 10 minutes, once
MAX_TRIES = 5  # wrong codes before a new one is needed
RESEND_SECONDS = 60  # wait between two emails to one address
MAX_PER_HOUR = 5  # emails to one address in an hour


class TooManyCodes(Exception):
    """No new code now; the text says when."""


def _key(kind: str, email: str) -> str:
    return f"signup-{kind}:{hashlib.sha256(email.encode()).hexdigest()}"


def _hash(email: str, code: str) -> str:
    return hmac.new(settings.APP_SECRET_KEY.encode(), f"signup-code:{email}:{code}".encode(), hashlib.sha256).hexdigest()


def create(email: str) -> str:
    """A new 6-digit code for this address; an earlier one stops working."""
    if not cache.add(_key("wait", email), 1, RESEND_SECONDS):
        raise TooManyCodes("We just sent a code to that email. Wait a minute before asking for another.")
    cache.add(_key("sent", email), 0, 3600)
    if cache.incr(_key("sent", email)) > MAX_PER_HOUR:
        raise TooManyCodes("Too many codes were sent to that email. Try again in an hour.")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    cache.set(_key("tries", email), 0, TTL_SECONDS)
    cache.set(_key("code", email), _hash(email, code), TTL_SECONDS)
    return code


def cancel(email: str) -> None:
    """The email could not be sent: forget the code, and let them ask again at once."""
    cache.delete_many([_key("code", email), _key("tries", email), _key("wait", email)])


def check(email: str, code: str) -> bool:
    """True once, for the right code in time. Each try is counted before the code is compared."""
    try:
        tries = cache.incr(_key("tries", email))
    except ValueError:  # no code, or it expired
        return False
    expected = cache.get(_key("code", email))
    if expected is None or tries > MAX_TRIES or not hmac.compare_digest(expected, _hash(email, code)):
        return False
    return bool(cache.delete(_key("code", email)))
