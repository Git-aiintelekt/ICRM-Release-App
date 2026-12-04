"""Short-lived caching of external responses, plus per-service health (last success, last error).

Every dashboard card and page reads through `cached()`, so one Jira/Bitbucket answer serves them all for
INTEGRATION_CACHE_SECONDS. "Refresh now" bumps a generation number, which makes every cached key stale at once
without touching anything else in the cache. Nothing is written to the database.
"""
import hashlib
import json
import threading
import time
from datetime import datetime

from django.conf import settings
from django.core.cache import cache

from .http import IntegrationError

_GENERATION_KEY = "integrations:generation"
_HEALTH_KEY = "integrations:health:{}"
_lock = threading.Lock()


def _generation() -> int:
    return cache.get_or_set(_GENERATION_KEY, 1, timeout=None)


def invalidate() -> None:
    with _lock:
        try:
            cache.incr(_GENERATION_KEY)
        except ValueError:
            cache.set(_GENERATION_KEY, 2, timeout=None)


def _key(service: str, name: str, args) -> str:
    digest = hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()[:32]
    return f"integrations:{_generation()}:{service}:{name}:{digest}"


def cached(service: str, name: str, args, fetch):
    """Return the cached value for (service, name, args), or call fetch() and cache it.

    A successful fetch marks the service healthy; an IntegrationError marks it unhealthy and is re-raised
    (errors are never cached, so the next request tries again).
    """
    key = _key(service, name, args)
    hit = cache.get(key)
    if hit is not None:
        return hit
    try:
        value = fetch()
    except IntegrationError as exc:
        mark_error(service, exc)
        raise
    cache.set(key, value, timeout=settings.INTEGRATION_CACHE_SECONDS)
    mark_ok(service)
    return value


STALE_KEEP_SECONDS = 7 * 24 * 3600
_refreshing: set[str] = set()


def _refresh(key: str, service: str, fetch) -> None:
    from django.db import connections
    try:
        cache.set(key, (_fetch_marked(service, fetch), time.time()), timeout=STALE_KEEP_SECONDS)
    except Exception:  # noqa: BLE001 - logged by the HTTP layer; the stale value stays and the next visit tries again
        pass
    finally:
        with _lock:
            _refreshing.discard(key)
        connections.close_all()  # this thread's own database connection


def _fetch_marked(service: str, fetch):
    try:
        value = fetch()
    except IntegrationError as exc:
        mark_error(service, exc)
        raise
    mark_ok(service)
    return value


def cached_or_stale(service: str, name: str, args, fetch, *, fresh=False):
    """Like cached(), for slow answers: once older than INTEGRATION_CACHE_SECONDS the last value is still returned
    at once, and a background thread fetches a new one for the next request (kept up to STALE_KEEP_SECONDS).
    Returns (value, time it was fetched as a Unix timestamp). fresh=True waits for a new value."""
    key = _key(service, name, args)
    hit = None if fresh else cache.get(key)
    if hit is not None:
        value, fetched_at = hit
        if time.time() - fetched_at > settings.INTEGRATION_CACHE_SECONDS:
            with _lock:
                start = key not in _refreshing
                _refreshing.add(key)
            if start:
                threading.Thread(target=_refresh, args=(key, service, fetch), daemon=True).start()
        return value, fetched_at
    value, fetched_at = _fetch_marked(service, fetch), time.time()
    cache.set(key, (value, fetched_at), timeout=STALE_KEEP_SECONDS)
    return value, fetched_at


def health(service: str) -> dict:
    return cache.get(_HEALTH_KEY.format(service)) or {"lastSuccessAt": None, "lastErrorAt": None, "lastError": None}


def mark_ok(service: str) -> None:
    state = health(service)
    state["lastSuccessAt"] = datetime.now().isoformat(timespec="seconds")
    cache.set(_HEALTH_KEY.format(service), state, timeout=None)


def mark_error(service: str, exc: Exception) -> None:
    state = health(service)
    state["lastErrorAt"] = datetime.now().isoformat(timespec="seconds")
    state["lastError"] = str(exc)
    cache.set(_HEALTH_KEY.format(service), state, timeout=None)
