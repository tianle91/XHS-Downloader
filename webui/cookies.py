"""Read browser cookie exports without flattening their domain/path scope."""

from http.cookiejar import Cookie, CookieJar
from re import fullmatch

from source.module.manager import Manager

MAX_COOKIE_FILE_BYTES = 1024 * 1024


def parse_cookies_txt(content: str) -> CookieJar:
    if len(content.encode("utf-8")) > MAX_COOKIE_FILE_BYTES:
        raise ValueError("cookies.txt must be 1 MiB or smaller.")
    lines = content.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() not in {
        "# Netscape HTTP Cookie File", "# HTTP Cookie File",
    }:
        raise ValueError("Choose a Netscape-format cookies.txt browser export.")

    jar = CookieJar()
    domains = tuple(domain.removeprefix(".") for domain in Manager.COOKIE_DOMAINS)
    for number, line in enumerate(lines[1:], start=2):
        http_only = line.startswith("#HttpOnly_")
        if http_only:
            line = line.removeprefix("#HttpOnly_")
        elif line.startswith("#") or not line.strip():
            continue
        fields = line.split("\t")
        error = f"Invalid cookies.txt entry on line {number}; export it again."
        if len(fields) != 7 or any(ord(c) < 32 for field in fields for c in field):
            raise ValueError(error)
        # Cookie names containing characters outside the RFC 6265 token set
        # (e.g. Reddit's barometric[cuid]) are rejected rather than corrupting
        # the jar, so skip them instead of failing the whole file.
        if not fullmatch(r"[!#$%&'*+\-.^_`|~0-9a-zA-Z]+", fields[5]):
            continue
        domain, subdomains, path, secure, expires, name, value = fields
        if (
            subdomains not in {"TRUE", "FALSE"}
            or secure not in {"TRUE", "FALSE"}
            or (subdomains == "TRUE") != domain.startswith(".")
            or not path.startswith("/")
            or not fullmatch(r"[!#$%&'*+\-.^_`|~0-9a-zA-Z]+", name)
            or ";" in value
            or (expires and not expires.isascii())
            or (expires and not expires.isdigit())
            or len(expires) > 20
        ):
            raise ValueError(error)
        host = domain.lower().removeprefix(".")
        if not any(host == root or host.endswith("." + root) for root in domains):
            continue
        # Browser exporters commonly use zero for session cookies.
        expiry = int(expires) if expires and int(expires) else None
        cookie = Cookie(
            version=0, name=name, value=value, port=None, port_specified=False,
            domain=domain.lower(), domain_specified=subdomains == "TRUE",
            domain_initial_dot=domain.startswith("."), path=path,
            path_specified=True, secure=secure == "TRUE", expires=expiry,
            discard=expiry is None, comment=None, comment_url=None,
            rest={"HttpOnly": None} if http_only else {}, rfc2109=False,
        )
        if not cookie.is_expired():
            jar.set_cookie(cookie)
    if not len(jar):
        raise ValueError("No unexpired XiaoHongShu / RedNote cookies found in this file.")
    return jar
