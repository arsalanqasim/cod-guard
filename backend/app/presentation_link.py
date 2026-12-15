"""Address and token formats shared by the presentation API and local tools."""

from ipaddress import IPv4Address, IPv4Network


TOKEN_PATTERN = r"^[0-9]{1,20}\.[0-9]{1,12}\.[a-f0-9]{64}$"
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
