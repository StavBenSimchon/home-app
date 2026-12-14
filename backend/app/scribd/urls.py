"""Scribd URL parsing and filename helpers.

Ported from the scribd-downloader engine (``scribd-downloader.py``) so the API
can validate links before they reach the download queue. Keep behaviour in
sync with ``parse_scribd_url`` in the vendored engine.
"""

import re
from urllib.parse import parse_qs, quote, unquote, urlparse

UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def is_scribd_host(hostname: str | None) -> bool:
    """Return True only for scribd.com and its real subdomains."""
    hostname = (hostname or "").lower().rstrip(".")
    return hostname == "scribd.com" or hostname.endswith(".scribd.com")


def parse_scribd_url(url: str | None) -> dict | None:
    """
    Parse a Scribd document URL.

    Accepts any scribd.com subdomain (www, de, es, fr, ...), http or https,
    a missing scheme, a missing title slug, and the legacy /doc/ path.
    Lookalike hosts such as notscribd.com are rejected.

    Returns:
        A dict with "doc_id", "slug", "secret_password" and "embed_url",
        or None if the URL is not a Scribd document link.
    """
    url = (url or "").strip()
    if not url:
        return None

    if "://" not in url:
        url = f"https://{url}"

    try:
        parsed = urlparse(url)
    except ValueError:
        return None

    if parsed.scheme not in {"http", "https"} or not is_scribd_host(parsed.hostname):
        return None

    match = re.match(r"^/(?:document|doc|embeds)/(\d+)(?:/([^/?#]*))?", parsed.path)
    if not match:
        return None

    doc_id = match.group(1)
    slug = unquote(match.group(2) or "")
    if slug == "content":
        # /embeds/<id>/content is the embed URL itself, not a title.
        slug = ""

    secret_values = parse_qs(parsed.query).get("secret_password")
    secret_password = secret_values[0] if secret_values else None

    embed_url = f"https://www.scribd.com/embeds/{doc_id}/content"
    if secret_password:
        embed_url += f"?secret_password={quote(secret_password, safe='')}"

    return {
        "doc_id": doc_id,
        "slug": slug,
        "secret_password": secret_password,
        "embed_url": embed_url,
    }


def redact_url(url: str | None) -> str:
    """Hide secret query values (e.g. secret_password) before printing a URL."""
    return re.sub(r"(secret_password=)[^&#]*", r"\1REDACTED", url or "")


def sanitize_filename(name: str | None, fallback: str = "scribd_document") -> str:
    """Make a string safe to use as a filename on Windows, macOS and Linux."""
    name = UNSAFE_FILENAME_CHARS.sub("_", name or "").strip().strip(".")
    return name or fallback