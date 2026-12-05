import http.client
import ipaddress
import socket
from urllib.parse import urlsplit
from urllib.request import BaseHandler, HTTPHandler, HTTPSHandler, ProxyHandler, build_opener


class BlockedDestination(Exception):
    """The article reader can only connect to public HTTP(S) destinations."""


IPV6_GLOBAL_UNICAST = ipaddress.ip_network("2000::/3")
IPV6_TRANSITION = (ipaddress.ip_network("2001::/32"), ipaddress.ip_network("2002::/16"))
PUBLIC_URL_REQUIRED = "Article URLs must use HTTP or HTTPS and have a public destination."
INVALID_ARTICLE_URL = "Invalid article URL."


class PublicURLHandler(BaseHandler):
    handler_order = 400

    def default_open(self, request):
        if request.type not in {"http", "https"}:
            raise BlockedDestination(PUBLIC_URL_REQUIRED)
        return None

    def http_request(self, request):
        try:
            url = urlsplit(request.full_url)
            port = url.port
        except ValueError:
            raise BlockedDestination(INVALID_ARTICLE_URL) from None

        if (
            not url.hostname
            or url.username is not None
            or url.password is not None
            or port == 0
        ):
            raise BlockedDestination(PUBLIC_URL_REQUIRED)
        return request

    https_request = http_request


def is_public(address):
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.scope_id is not None or ip not in IPV6_GLOBAL_UNICAST:
            return False
        for network in IPV6_TRANSITION:
            if ip in network:
                return False
    return True


def connect_public(address, timeout, source_address=None):
    host, port = address
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not addresses:
        raise BlockedDestination("Article URL resolved to no addresses.")
    for _, _, _, _, sockaddr in addresses:
        address_ip = sockaddr[0]
        if not is_public(address_ip):
            raise BlockedDestination("Article URL resolved to a non-public address.")

    last_error = None
    for family, kind, protocol, _, sockaddr in addresses:
        connection = socket.socket(family, kind, protocol)
        try:
            connection.settimeout(timeout)
            if source_address is not None:
                connection.bind(source_address)
            connection.connect(sockaddr)
        except OSError as exc:
            connection.close()
            last_error = exc
        else:
            return connection
    raise last_error


class PublicHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = connect_public


class PublicHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = connect_public


class PublicHTTPHandler(HTTPHandler):
    def http_open(self, request):
        return self.do_open(PublicHTTPConnection, request)


class PublicHTTPSHandler(HTTPSHandler):
    def https_open(self, request):
        return self.do_open(PublicHTTPSConnection, request, context=self._context)


# A system proxy could resolve and connect to a different destination.
def public_opener(*handlers):
    return build_opener(
        ProxyHandler({}), PublicURLHandler(), PublicHTTPHandler(), PublicHTTPSHandler(), *handlers
    )


PUBLIC_OPENER = public_opener()
urlopen = PUBLIC_OPENER.open
