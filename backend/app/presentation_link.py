"""Address and token formats shared by the presentation API and local tools."""

from ipaddress import IPv4Address, IPv4Network
import re
from urllib.parse import urlsplit


TOKEN_PATTERN = r"^[0-9]{1,20}\.[0-9]{1,12}\.[a-f0-9]{64}$"
META_WEBHOOK = "/presentation/meta/webhook"
META_CALLBACK_LIMIT = 256 * 1024
SHOPIFY_TEST_WEBHOOK = "/presentation/shopify/webhook"
SHOPIFY_TEST_CALLBACK_LIMIT = 1024 * 1024
SHOPIFY_TEST_ORDER_LABEL = "[Shopify test order] "
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
}
LOCAL_NETWORKS = tuple(IPv4Network(network) for network in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.1/32",
))


def local_ip(value):
    ip = IPv4Address(value)
    if not any(ip in network for network in LOCAL_NETWORKS):
        raise ValueError("Use a private IPv4 address or 127.0.0.1 for a local check")
    return str(ip)


def presentation_origin(value, *, allow_lan=False):
    parts = urlsplit(value)
    if (parts.path not in ("", "/") or parts.username is not None or parts.query or parts.fragment
            or not parts.hostname or (parts.port is not None and not 1 <= parts.port <= 65535)):
        raise ValueError("Use an origin with no credentials, path, or query")
    if parts.scheme == "https" and re.fullmatch(r"[a-z0-9.-]+", parts.hostname):
        return f"https://{parts.netloc.lower()}"
    if parts.scheme == "http" and parts.port:
        host = local_ip(parts.hostname)
        if allow_lan or host == "127.0.0.1":
            return f"http://{host}:{parts.port}"
    raise ValueError("Use HTTPS for the public tunnel or a permitted private HTTP origin")
