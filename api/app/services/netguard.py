"""Stops user-supplied server names from reaching our own network."""
import ipaddress
import socket

MAIL_PORTS = {25, 143, 465, 587, 993, 2525}


def check_mail_server(host: str, port: int) -> None:
    """Raises ValueError with a user-safe message."""
    if port not in MAIL_PORTS:
        raise ValueError("Use a standard mail port: 993 or 143 for incoming, 465 or 587 for outgoing")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ValueError("That mail server name could not be found")
    if not infos or any(not ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos):
        raise ValueError("That mail server is not reachable from here")
