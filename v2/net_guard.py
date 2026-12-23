"""Where the API writer may connect: never to a cloud machine's metadata service, and with a key only over https or to this machine, the local network or Tailscale."""
import ipaddress
import socket
import urllib.parse

# Tailscale hands out addresses from the shared CGNAT range; Python does not call those private
CGNAT = ipaddress.ip_network("100.64.0.0/10")
# cloud metadata services outside the link-local range (Alibaba, AWS over IPv6)
METADATA = {ipaddress.ip_address("100.100.100.200"), ipaddress.ip_address("fd00:ec2::254")}


def _trusted(address):
    return address.is_private or address.is_loopback or address in CGNAT


def _local(host):
    host = (host or "").strip("[]").lower()
    # a name on the local network or the Tailscale overlay; Tailscale already encrypts the link
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith((".local", ".ts.net", ".tailscale.net")):
        return True
    try:
        return _trusted(ipaddress.ip_address(host))
    except ValueError:
        pass
    try:
        for info in socket.getaddrinfo(host, None):
            try:
                address = ipaddress.ip_address(info[4][0].split("%")[0])
            except ValueError:
                continue
            if _trusted(address):
                return True
    except OSError:
        return False
    return False


def _forbidden(host):
    """Whether the name leads to a link-local, multicast or metadata address: no model server lives there."""
    try:
        found = {info[4][0].split("%")[0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    for address in map(ipaddress.ip_address, found):
        address = getattr(address, "ipv4_mapped", None) or address
        if address.is_link_local or address.is_multicast or address in METADATA:
            return True
    return False


def require_secure_url(url, secret=""):
    """Raise for an address no model server has, or when `secret` would cross plain http to a remote host; https and local, LAN or Tailscale http stay allowed."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("The address must be a full http:// or https:// URL.")
    if _forbidden(parts.hostname):
        raise ValueError("This address is link-local or a cloud metadata service, not an API endpoint.")
    if secret and parts.scheme == "http" and not _local(parts.hostname):
        raise ValueError("Refusing to send a key over plain http to a remote host; use https or a local address.")
