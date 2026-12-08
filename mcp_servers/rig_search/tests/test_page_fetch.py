"""Page reader's public-address and MCP contract checks."""

import json
import socket
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest

from rig_search import mcp, page_fetch


def test_rejects_private_dns_and_non_https():
    with patch.object(socket, "getaddrinfo", return_value=[(socket.AF_INET, 1, 0, "", ("10.0.0.3", 443))]):
        with pytest.raises(ValueError, match="public internet"):
            page_fetch._public_address("https://example.org/private")
    with pytest.raises(ValueError, match="public HTTPS"):
        page_fetch._public_address("http://example.org/")
    with pytest.raises(ValueError, match="public HTTPS"):
        page_fetch._public_address("https://user:pass@example.org/")


def test_prefers_public_ipv4_when_dns_has_both_families():
    answers = [
        (socket.AF_INET6, 1, 0, "", ("2600:1901:0:c831::", 443, 0, 0)),
        (socket.AF_INET, 1, 0, "", ("34.107.134.59", 443)),
    ]
    with patch.object(socket, "getaddrinfo", return_value=answers):
        _, address = page_fetch._public_address("https://pubmed.ncbi.nlm.nih.gov/39389132/")
    assert address == "34.107.134.59"


def test_mcp_fetch_page_returns_bounded_cpu_text():
    with patch.object(mcp, "fetch_page", return_value={"url": "https://example.org/a",
                                                    "title": "Source", "text": "Evidence",
                                                    "executor": "cpu_single"}) as fetch:
        result = mcp.tool_call({"name": "fetch_page", "arguments": {
            "url": "https://example.org/a", "max_chars": 1000}}, "")
    assert not result["isError"]
    assert json.loads(result["content"][0]["text"])["text"] == "Evidence"
    fetch.assert_called_once_with("https://example.org/a", 1000, rendering="direct")
    assert mcp.tool_call({"name": "fetch_page", "arguments": {
        "url": "https://example.org/a", "max_chars": True}}, "")["isError"]


def test_page_reader_retains_bounded_same_site_links():
    page = page_fetch._Text("https://example.org/start")
    page.feed('<nav><a href="/about">About</a><a href="https://other.org/">Outside</a>'
              '<a href="/projects"><strong>Projects</strong></a></nav>')
    assert page.links == [
        {"url": "https://example.org/about", "label": "About"},
        {"url": "https://example.org/projects", "label": "Projects"},
    ]


def test_mcp_fetch_failure_has_routable_status():
    error = page_fetch.FetchError("blocked", "origin_blocked", 403, False)
    with patch.object(mcp, "fetch_page", side_effect=error):
        result = mcp.tool_call({"name": "fetch_page", "arguments": {
            "url": "https://example.org/a"}}, "")
    assert result["isError"]
    assert result["structuredContent"] == {
        "url": "https://example.org/a", "error": "blocked", "executor": "cpu_single",
        "failure_class": "origin_blocked", "http_status": 403, "retryable": False}


def test_explicit_renderer_validates_final_host_and_detects_bot_checks():
    rendered = ("https://r.jina.ai/http://example.org/a", "text/plain", """
Title: Source title
URL Source: http://example.org/a
Final URL: https://example.org/a
Markdown Content:
Verified evidence from the source.
""")
    public = lambda value: (urlsplit(value), "93.184.216.34")
    with patch.object(page_fetch, "_public_address", side_effect=public), \
            patch.object(page_fetch, "_download", return_value=rendered):
        result = page_fetch.fetch_page("https://example.org/a", 1000, rendering="rendered")
    assert result["text"] == "Verified evidence from the source."
    assert result["executor"] == "cpu_single"
    assert result["rendering"] == "external_text_renderer"

    no_redirect_header = (rendered[0], rendered[1], rendered[2].replace(
        "Final URL: https://example.org/a\n", ""))
    with patch.object(page_fetch, "_public_address", side_effect=public), \
            patch.object(page_fetch, "_download", return_value=no_redirect_header):
        without_final = page_fetch.fetch_page(
            "https://example.org/a", 1000, rendering="rendered")
    assert without_final["url"] == "https://example.org/a"

    blocked = (rendered[0], rendered[1], rendered[2].replace(
        "Verified evidence from the source.", "Performing security verification; requires CAPTCHA"))
    with patch.object(page_fetch, "_public_address", side_effect=public), \
            patch.object(page_fetch, "_download", return_value=blocked), \
            pytest.raises(page_fetch.FetchError, match="bot verification") as caught:
        page_fetch.fetch_page("https://example.org/a", 1000, rendering="rendered")
    assert caught.value.failure_class == "origin_blocked"


def test_renderer_rejects_changed_final_host():
    packet = ("https://r.jina.ai/http://example.org/a", "text/plain", """
Title: Wrong source
URL Source: http://example.org/a
Final URL: https://attacker.example/a
Markdown Content:
Not admitted.
""")
    public = lambda value: (urlsplit(value), "93.184.216.34")
    with patch.object(page_fetch, "_public_address", side_effect=public), \
            patch.object(page_fetch, "_download", return_value=packet), \
            pytest.raises(page_fetch.FetchError, match="final host"):
        page_fetch.fetch_page("https://example.org/a", 1000, rendering="rendered")


def test_direct_reader_rejects_javascript_only_shell():
    shell = ("https://example.org/app", "text/html", """
<html><head><title>Program</title></head><body>
Please wait while the program loads. Your browser has JavaScript disabled.
</body></html>
""")
    with patch.object(page_fetch, "_download", return_value=shell), \
            pytest.raises(page_fetch.FetchError, match="JavaScript application shell") as caught:
        page_fetch.fetch_page("https://example.org/app", 1000)
    assert caught.value.failure_class == "render_required"
    assert caught.value.http_status == 200

    loading = (shell[0], shell[1], "<html><body>Loading<br>Loading</body></html>")
    with patch.object(page_fetch, "_download", return_value=loading), \
            pytest.raises(page_fetch.FetchError) as short:
        page_fetch.fetch_page("https://example.org/app", 1000)
    assert short.value.failure_class == "render_required"


def test_mcp_timeout_is_retryable():
    with patch.object(mcp, "fetch_page", side_effect=TimeoutError("read timed out")):
        result = mcp.tool_call({"name": "fetch_page", "arguments": {
            "url": "https://example.org/a"}}, "")
    assert result["structuredContent"]["failure_class"] == "timeout"
    assert result["structuredContent"]["retryable"] is True


def test_pdf_text_is_bounded_hashed_and_uses_poppler():
    body = b"%PDF-1.7\nfixture"
    commands = []

    def command(name, arguments, supplied, timeout):
        commands.append((name, arguments, supplied, timeout))
        if name == "pdfinfo":
            return b"Title: Efficient Inference\nAuthor: Test Authors\nPages: 12\n"
        return (b"Abstract\n" + b"Useful deterministic paper text. " * 20)

    with patch.object(page_fetch, "_download_pdf", return_value=(
            "https://example.org/paper.pdf", "application/pdf", body)), \
            patch.object(page_fetch, "_pdf_command", side_effect=command):
        result = page_fetch.fetch_pdf_text(
            "https://example.org/paper.pdf", max_chars=500, max_pages=5)
    assert result["title"] == "Efficient Inference"
    assert result["author"] == "Test Authors"
    assert result["page_count"] == 12
    assert result["pages_extracted"] == 5
    assert result["truncated"] is True
    assert len(result["sha256"]) == 64
    assert result["executor"] == "cpu_single"
    assert commands[1][1] == ["-f", "1", "-l", "5", "-", "-"]


def test_pdf_text_rejects_empty_extraction_and_bad_limits():
    body = b"%PDF-1.7\nfixture"
    with patch.object(page_fetch, "_download_pdf", return_value=(
            "https://example.org/scan.pdf", "application/pdf", body)), \
            patch.object(page_fetch, "_pdf_command", side_effect=[b"Pages: 2\n", b"tiny"]), \
            pytest.raises(page_fetch.FetchError) as caught:
        page_fetch.fetch_pdf_text("https://example.org/scan.pdf")
    assert caught.value.failure_class == "no_extractable_text"
    with pytest.raises(ValueError):
        page_fetch.fetch_pdf_text("https://example.org/a.pdf", max_pages=0)


def test_mcp_pdf_contract_calls_reference_extractor():
    packet = {"url": "https://example.org/a.pdf", "title": "Paper", "text": "Evidence",
              "executor": "cpu_single", "sha256": "a" * 64}
    with patch.object(mcp, "fetch_pdf_text", return_value=packet) as fetch:
        result = mcp.tool_call({"name": "fetch_pdf_text", "arguments": {
            "url": "https://example.org/a.pdf", "max_chars": 5000, "max_pages": 10}}, "")
    assert not result["isError"]
    fetch.assert_called_once_with("https://example.org/a.pdf", 5000, 10)
