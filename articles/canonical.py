from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import tldextract

TRACKING_KEYS = {"gclid", "fbclid", "mc_eid", "gclsrc", "dclid", "msclkid"}
EXTRACTOR = tldextract.TLDExtract(suffix_list_urls=())


class CanonicalUrlError(ValueError):
    pass


def destination(url):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not host.endswith("google.com"):
        return url
    target = redirect_target(parse_qsl(parts.query))
    if target is None:
        return url
    return target


def redirect_target(pairs):
    for key, value in pairs:
        if key != "q" and key != "url":
            continue
        if value.startswith("http://") or value.startswith("https://"):
            return value
    return None


def normalize_url(url):
    landed = destination(url.strip())
    parts = urlsplit(landed)
    if parts.hostname is None:
        raise CanonicalUrlError("URL has no host.")
    scheme = http_scheme(parts.scheme.lower())
    host = host_without_default_port(parts.hostname.lower(), parts.port)
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/")
    query = urlencode(kept_query(parse_qsl(parts.query, keep_blank_values=True)))
    return urlunsplit((scheme, host, path, query, ""))


def http_scheme(scheme):
    if scheme == "http":
        return scheme
    if scheme == "https":
        return scheme
    raise CanonicalUrlError("URL scheme is not http or https.")


def host_without_default_port(host, port):
    if port is None:
        return host
    if port == 80:
        return host
    if port == 443:
        return host
    return f"{host}:{port}"


def page_canonical(href, page_url):
    if href is None:
        return None
    text = href.strip()
    if text == "":
        return None
    try:
        return normalize_url(urljoin(page_url, text))
    except CanonicalUrlError:
        return None


def same_registrable(left, right):
    left_name = registrable_domain(hostname_of(left))
    right_name = registrable_domain(hostname_of(right))
    if left_name is None:
        return False
    if right_name is None:
        return False
    return left_name == right_name


def hostname_of(url):
    parts = urlsplit(url)
    if parts.hostname is None:
        return ""
    return parts.hostname.lower()


def registrable_domain(host):
    text = host.lower().rstrip(".")
    if text == "":
        return None
    registered = EXTRACTOR(text).registered_domain
    if registered == "":
        return None
    return registered


def kept_query(pairs):
    kept = []
    for key, value in pairs:
        if key.startswith("utm_"):
            continue
        if key in TRACKING_KEYS:
            continue
        kept.append((key, value))
    return kept
