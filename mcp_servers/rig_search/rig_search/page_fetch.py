"""Bounded public HTTPS page reader for CPU-side source verification."""

import http.client
from html.parser import HTMLParser
import hashlib
import ipaddress
import os
import re
import shutil
import socket
import ssl
import subprocess
import time
from urllib.parse import urljoin, urlsplit


MAX_BYTES = 1_000_000
PDF_MAX_BYTES = 25_000_000
MAX_REDIRECTS = 3
SKIP_TAGS = {"script", "style", "nav", "footer", "header", "aside"}
RENDERER_HOST = "r.jina.ai"


class FetchError(ValueError):
    """A safe, structured public-page failure for routing decisions."""

    def __init__(self, message, failure_class="fetch_failed", http_status=None,
                 retryable=False):
        super().__init__(message)
        self.failure_class = failure_class
        self.http_status = http_status
        self.retryable = retryable


class _Text(HTMLParser):
    def __init__(self, base_url=""):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.skip = 0
        self.title = False
        self.title_parts = []
        self.parts = []
        self.links = []
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.anchor = {"href": dict(attrs).get("href", ""), "label": []}
        if tag in SKIP_TAGS:
            self.skip += 1
        elif tag == "title":
            self.title = True
        elif tag in {"p", "br", "li", "div", "h1", "h2", "h3", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor:
            target = urljoin(self.base_url, self.anchor["href"])
            source = urlsplit(self.base_url)
            parsed = urlsplit(target)
            label = " ".join("".join(self.anchor["label"]).split())[:120]
            if (parsed.scheme == "https" and parsed.hostname == source.hostname and
                    target != self.base_url and len(target) <= 2048 and
                    not any(link["url"] == target for link in self.links) and len(self.links) < 40):
                self.links.append({"url": target, "label": label or parsed.path})
            self.anchor = None
        if tag in SKIP_TAGS and self.skip:
            self.skip -= 1
        elif tag == "title":
            self.title = False

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor["label"].append(data)
        if self.title:
            self.title_parts.append(data)
        elif not self.skip:
            self.parts.append(data)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout):
        super().__init__(host, port=443, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, 443), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def _public_address(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or
            parsed.password or parsed.port not in (None, 443) or
            "." not in parsed.hostname or parsed.hostname.endswith(".local")):
        raise ValueError("only public HTTPS URLs on port 443 are supported")
    addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError("URL resolves outside the public internet")
    # Prefer IPv4 when a public host has both families: this Pi has no IPv6 route.
    # Validate every DNS answer above before selecting a pinned address.
    return parsed, min(addresses, key=lambda address: (
        ipaddress.ip_address(address).version != 4, address))


def _http_failure(status):
    if status in (401, 403):
        return FetchError(f"page origin denied automated retrieval: HTTP {status}",
                          "origin_blocked", status, False)
    if status == 404:
        return FetchError("page was not found: HTTP 404", "not_found", 404, False)
    if status == 429:
        return FetchError("page origin rate limited retrieval: HTTP 429",
                          "rate_limited", 429, True)
    return FetchError(f"unsupported page response: HTTP {status}",
                      "upstream_unavailable" if status >= 500 else "unsupported_response",
                      status, status >= 500)


def _download(url, timeout, accepted_types, user_agent):
    """Download a bounded public resource with validated, pinned redirects."""
    current = url
    for redirect in range(MAX_REDIRECTS + 1):
        parsed, address = _public_address(current)
        connection = _PinnedHTTPS(parsed.hostname, address, timeout)
        try:
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            connection.request("GET", path, headers={"User-Agent": user_agent,
                                                       "Accept": ",".join(accepted_types)})
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location or redirect == MAX_REDIRECTS:
                    raise FetchError("redirect limit or missing Location", "redirect_failed")
                current = urljoin(current, location)
                continue
            content_type = response.getheader("Content-Type", "").lower()
            if response.status != 200:
                raise _http_failure(response.status)
            if not any(content_type.startswith(item) for item in accepted_types):
                raise FetchError(f"unsupported page content type: {content_type or 'missing'}",
                                 "unsupported_content")
            body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise FetchError("page exceeds size limit", "result_limit")
            charset = response.headers.get_content_charset() or "utf-8"
            return current, content_type, body.decode(charset, errors="replace")
        finally:
            connection.close()
    raise FetchError("redirect limit", "redirect_failed")


def _download_pdf(url, timeout):
    """Download one bounded PDF while retaining redirect and DNS protections."""
    current = url
    for redirect in range(MAX_REDIRECTS + 1):
        parsed, address = _public_address(current)
        connection = _PinnedHTTPS(parsed.hostname, address, timeout)
        try:
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            connection.request("GET", path, headers={
                "User-Agent": "Mozilla/5.0 (compatible; rig-search/0.4; PDF verification)",
                "Accept": "application/pdf",
            })
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location or redirect == MAX_REDIRECTS:
                    raise FetchError("redirect limit or missing Location", "redirect_failed")
                current = urljoin(current, location)
                continue
            if response.status != 200:
                raise _http_failure(response.status)
            content_type = response.getheader("Content-Type", "").lower()
            body = response.read(PDF_MAX_BYTES + 1)
            if len(body) > PDF_MAX_BYTES:
                raise FetchError("PDF exceeds 25 MB limit", "result_limit")
            if not body.startswith(b"%PDF-"):
                raise FetchError(
                    f"source did not return a PDF: {content_type or 'missing content type'}",
                    "unsupported_content")
            return current, content_type, body
        finally:
            connection.close()
    raise FetchError("redirect limit", "redirect_failed")


def _pdf_command(name, arguments, body, timeout):
    executable = shutil.which(name)
    if not executable:
        raise FetchError(f"required PDF utility is unavailable: {name}",
                         "dependency_unavailable")
    try:
        result = subprocess.run(
            [executable, *arguments], input=body, capture_output=True,
            timeout=timeout, env={"LC_ALL": "C.UTF-8", "PATH": os.defpath})
    except subprocess.TimeoutExpired as exc:
        raise FetchError(f"{name} timed out", "timeout", retryable=True) from exc
    if result.returncode:
        raise FetchError(f"{name} could not process the PDF", "invalid_document")
    return result.stdout


def fetch_pdf_text(url, max_chars=40000, max_pages=25, timeout=30):
    """Fetch and deterministically extract a bounded prefix of a public PDF."""
    if type(max_chars) is not int or not 500 <= max_chars <= 100000:
        raise ValueError("max_chars must be between 500 and 100000")
    if type(max_pages) is not int or not 1 <= max_pages <= 100:
        raise ValueError("max_pages must be between 1 and 100")
    started = time.monotonic()
    current, content_type, body = _download_pdf(url, timeout)
    info_output = _pdf_command("pdfinfo", ["-"], body, timeout).decode(
        "utf-8", errors="replace")
    info = {}
    for line in info_output.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            info[key.strip().casefold()] = " ".join(value.split())
    raw_text = _pdf_command(
        "pdftotext", ["-f", "1", "-l", str(max_pages), "-", "-"],
        body, timeout).decode("utf-8", errors="replace")
    text = "\n".join(line.rstrip() for line in raw_text.splitlines()).strip()
    if len(text) < 100:
        raise FetchError("PDF has no useful extractable text", "no_extractable_text")
    page_count = int(info["pages"]) if info.get("pages", "").isdigit() else None
    return {
        "url": current,
        "title": info.get("title", ""),
        "author": info.get("author", ""),
        "page_count": page_count,
        "pages_extracted": min(max_pages, page_count) if page_count else max_pages,
        "text": text[:max_chars],
        "chars_fetched": min(len(text), max_chars),
        "truncated": len(text) > max_chars or bool(page_count and page_count > max_pages),
        "sha256": hashlib.sha256(body).hexdigest(),
        "source_bytes": len(body),
        "content_type": content_type,
        "executor": "cpu_single",
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }


def _direct_page(url, max_chars, timeout, started):
    current, content_type, body = _download(
        url, timeout, ("text/html", "application/xhtml+xml"),
        "Mozilla/5.0 (compatible; rig-search/0.4; source verification)")
    page = _Text(current)
    page.feed(body)
    text = "\n".join(" ".join(part.split()) for part in "".join(
        page.parts).splitlines() if part.strip())
    shell_markers = ("javascript disabled", "please wait while the program loads",
                     "enable javascript to run this app")
    normalized = text.casefold()
    if ((len(text) < 1000 and any(marker in normalized for marker in shell_markers)) or
            (len(text) < 200 and "loading" in normalized)):
        raise FetchError("page returned an empty JavaScript application shell",
                         "render_required", 200, False)
    return {"url": current, "title": " ".join("".join(page.title_parts).split()),
            "text": text[:max_chars], "chars_fetched": min(len(text), max_chars),
            "truncated": len(text) > max_chars, "links": page.links,
            "content_type": content_type, "rendering": "direct",
            "executor": "cpu_single", "elapsed_seconds": round(time.monotonic() - started, 3)}


def _rendered_page(url, max_chars, timeout, started):
    source, _ = _public_address(url)
    renderer_url = f"https://{RENDERER_HOST}/http://{source.hostname}{source.path or '/'}"
    if source.query:
        renderer_url += "?" + source.query
    _, content_type, body = _download(
        renderer_url, timeout, ("text/plain", "text/markdown"),
        "rig-search/0.4 rendered public-page verification")
    packet = body.lstrip()
    title_match = re.search(r"\ATitle:[ \t]*(.*?)\n", packet)
    content_match = re.search(r"^Markdown Content:[ \t]*\n(.*)\Z", packet,
                              re.MULTILINE | re.DOTALL)
    if not title_match or not content_match:
        raise FetchError("renderer response did not match the reviewed contract",
                         "renderer_contract")
    final_match = re.search(r"^Final URL:[ \t]*(https://\S+)[ \t]*$", packet, re.MULTILINE)
    title, final_url, text = (title_match.group(1),
                              final_match.group(1) if final_match else url,
                              content_match.group(1))
    final, _ = _public_address(final_url)
    if final.hostname != source.hostname:
        raise FetchError("renderer final host differs from the admitted source",
                         "renderer_boundary")
    blocked_markers = ("performing security verification", "requiring captcha",
                       "requires captcha", "verify you are not a bot",
                       "target url returned error 403", "why have i been blocked")
    if any(marker in packet[:6000].casefold() for marker in blocked_markers):
        raise FetchError("rendered source is still blocked by bot verification",
                         "origin_blocked", 403, False)
    text = text.strip()
    return {"url": final_url, "title": title.strip(), "text": text[:max_chars],
            "chars_fetched": min(len(text), max_chars), "truncated": len(text) > max_chars,
            "links": [], "content_type": content_type, "rendering": "external_text_renderer",
            "renderer": RENDERER_HOST, "executor": "cpu_single",
            "elapsed_seconds": round(time.monotonic() - started, 3)}


def fetch_page(url, max_chars=12000, timeout=12, rendering="direct"):
    """Fetch one selected page on CPU using an explicit retrieval strategy."""
    started = time.monotonic()
    if rendering == "direct":
        return _direct_page(url, max_chars, timeout, started)
    if rendering == "rendered":
        return _rendered_page(url, max_chars, max(timeout, 30), started)
    raise ValueError("rendering must be direct or rendered")
