from __future__ import annotations

import ipaddress
import logging
import socket
import uuid
from urllib.parse import urljoin, urlparse

import httpx

from app.core.static_paths import avatar_file, avatar_url

logger = logging.getLogger(__name__)


def _is_safe_url(url: str) -> bool:
    """Reject URLs that target private/internal/link-local networks (SSRF protection)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = parsed.hostname
    if not hostname:
        return False
    # Reject obvious internal hostnames
    if hostname in ("localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]"):
        return False
    # Resolve DNS and check IP ranges
    try:
        for info in socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                logger.warning("_is_safe_url: rejected %s (resolves to private IP %s)", url, ip)
                return False
    except (socket.gaierror, ValueError):
        return False
    return True


async def download_org_logo(website_or_domain: str, org_id: uuid.UUID) -> str | None:
    """Download an organization's favicon/logo and save to static/avatars/.

    Tries favicon.ico directly first; falls back to parsing <link rel="icon">
    from the homepage HTML.

    Args:
        website_or_domain: A full URL (e.g. https://example.com) or bare domain
                           (e.g. example.com).
        org_id: The Organization UUID, used to name the saved file.

    Returns:
        The local URL path ``/static/avatars/org_{org_id}.png`` on success,
        or ``None`` on any failure.
    """
    # Normalise input to a full URL with http/https scheme only
    raw = website_or_domain.strip()
    if not raw:
        return None

    parsed = urlparse(raw)
    if parsed.scheme in ("http", "https"):
        base_url = f"{parsed.scheme}://{parsed.netloc}"
        domain = parsed.netloc
    elif parsed.scheme == "":
        # Bare domain or path-only string — prepend https
        base_url = f"https://{raw.lstrip('/')}"
        domain = raw.split("/")[0]
    else:
        logger.warning("download_org_logo: rejected non-http/https scheme %r", parsed.scheme)
        return None

    if not domain:
        return None

    # SSRF protection: reject private/internal network targets
    if not _is_safe_url(base_url):
        logger.warning("download_org_logo: rejected unsafe URL %r for org %s", base_url, org_id)
        return None

    filename = f"org_{org_id}.png"
    filepath = avatar_file(filename)

    async def _save_bytes(content: bytes) -> str:
        filepath.write_bytes(content)
        return avatar_url(filename)

    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            # --- Attempt 1: direct favicon.ico ---
            favicon_url = f"{base_url}/favicon.ico"
            try:
                resp = await client.get(favicon_url)
                if resp.status_code == 200 and resp.content:
                    return await _save_bytes(resp.content)
            except Exception:
                logger.exception("Failed to download favicon.ico for org %s from %s", org_id, favicon_url)

            # --- Attempt 2: parse <link rel="icon"> from homepage HTML ---
            try:
                home_resp = await client.get(base_url)
                if home_resp.status_code == 200:
                    html = home_resp.text
                    # Simple regex-free scan for <link rel="icon"/"shortcut icon">
                    icon_href: str | None = None
                    import re
                    for pattern in [
                        r'<link[^>]+rel=["\'](?:shortcut icon|icon)["\'][^>]+href=["\']([^"\']+)["\']',
                        r'<link[^>]+href=["\']([^"\']+)["\'][^>]+rel=["\'](?:shortcut icon|icon)["\']',
                    ]:
                        match = re.search(pattern, html, re.IGNORECASE)
                        if match:
                            icon_href = match.group(1).strip()
                            break

                    if icon_href:
                        # Resolve relative URLs
                        icon_url = urljoin(base_url, icon_href)
                        if not _is_safe_url(icon_url):
                            return None
                        icon_resp = await client.get(icon_url)
                        if icon_resp.status_code == 200 and icon_resp.content:
                            return await _save_bytes(icon_resp.content)
            except Exception:
                logger.exception("Failed to parse homepage icon for org %s from %s", org_id, base_url)

    except Exception:
        logger.debug("download_org_logo: failed for org %s / %s", org_id, website_or_domain)

    return None
