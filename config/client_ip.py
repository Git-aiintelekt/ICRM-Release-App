"""The address a request came from, for the rate limits and the audit log."""
import re

from rest_framework.throttling import BaseThrottle


def client_ip(request) -> str | None:
    """X-Forwarded-For is read only behind NUM_PROXIES proxies: anyone can send that header, with any address in it.
    IIS adds the client's port, which changes with every connection: it is left out."""
    address = BaseThrottle().get_ident(request) or ""
    match = re.fullmatch(r"(\d+\.\d+\.\d+\.\d+):\d+|\[([0-9A-Fa-f:.]+)\](?::\d+)?", address)
    return (match[1] or match[2]) if match else address or None
