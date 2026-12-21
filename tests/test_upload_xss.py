#!/usr/bin/env python3
"""Regression tests for upload.html download_url XSS (audit PR1).

Static tests only: this file never executes the page's JavaScript.
It (1) reproduces the old innerHTML string-interpolation sink in Python
and shows an HTML parser sees an injected <img onerror> element, and
(2) asserts the fixed page builds the link with safe DOM APIs, validates
the URL against an https host allowlist, sets rel=noopener, and ships a
hash-based CSP (no 'unsafe-inline') whose hashes match the inline
script/style exactly.

Run: python3 -m unittest discover -s tests -v   (or python3 tests/test_upload_xss.py)
"""
import base64
import hashlib
import html
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

PAGE = Path(__file__).resolve().parent.parent / "upload.html"
MALICIOUS = 'https://example.invalid/"><img src=x onerror="alert(1)">'


class TagCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def parse(fragment):
    parser = TagCollector()
    parser.feed(fragment)
    return parser.tags


def allowed(url):
    """Mirror of the page's allowlist rules, for fixture checking."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    if parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower()
    return (
        host in {"github.com", "raw.githubusercontent.com", "hkteddychan.github.io"}
        or host == "tedton.hk"
        or host.endswith(".tedton.hk")
    )


class OldSinkReproduction(unittest.TestCase):
    def test_old_innerhtml_template_injects_img_onerror(self):
        # Exact shape of the pre-fix sink:
        #   downloadLink.innerHTML = `<a href="${resp.download_url}" target="_blank">${resp.download_url}</a>`;
        fragment = f'<a href="{MALICIOUS}" target="_blank">{MALICIOUS}</a>'
        tags = parse(fragment)
        injected = [attrs for tag, attrs in tags if tag == "img"]
        self.assertTrue(injected, "expected injected <img> in old template")
        self.assertIn("onerror", injected[0])

    def test_textcontent_model_is_inert(self):
        # textContent assignment is equivalent to inserting escaped text:
        # the parser must see no element at all from the payload.
        fragment = f'<a href="https://n8n.tedton.hk/f/1">{html.escape(MALICIOUS)}</a>'
        self.assertEqual([t for t, _ in parse(fragment)], ["a"])


class FixedPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = PAGE.read_text(encoding="utf-8")

    def test_no_innerhtml_sink(self):
        self.assertNotIn("innerHTML", self.src)

    def test_safe_dom_construction(self):
        self.assertIn("document.createElement('a')", self.src)
        self.assertIn("link.textContent = safeUrl.href", self.src)
        self.assertIn("link.href = safeUrl.href", self.src)
        self.assertIn("downloadLink.replaceChildren(link)", self.src)

    def test_rel_noopener(self):
        self.assertIn("link.rel = 'noopener noreferrer'", self.src)
        self.assertIn("link.target = '_blank'", self.src)
        # No raw target=_blank anchor markup left in the page.
        self.assertNotIn('target="_blank"', self.src)

    def test_url_allowlist_present(self):
        for host in ("github.com", "raw.githubusercontent.com",
                     "hkteddychan.github.io", ".tedton.hk"):
            self.assertIn(host, self.src)
        self.assertIn("url.protocol !== 'https:'", self.src)
        self.assertIn("url.username || url.password", self.src)

    def test_allowlist_fixtures(self):
        for good in (
            "https://n8n.tedton.hk/webhook/file/abc",
            "https://github.com/hkteddychan/n8n-file-store/raw/main/test_upload.txt",
            "https://raw.githubusercontent.com/hkteddychan/n8n-file-store/main/test_upload.txt",
            "https://hkteddychan.github.io/n8n-file-store/test_upload.txt",
        ):
            self.assertTrue(allowed(good), good)
        for bad in (
            MALICIOUS,
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "http://n8n.tedton.hk/file/abc",
            "//evil.example/file",
            "https://evil.example/file",
            "https://github.com.evil.example/file",
            "https://evilgithub.com/file",
            "https://n8n.tedton.hk.evil.example/file",
            "https://user:pass@n8n.tedton.hk/file",
            "",
            "not a url",
        ):
            self.assertFalse(allowed(bad), bad)

    def test_csp_meta_hash_based_no_unsafe_inline(self):
        match = re.search(
            r'<meta http-equiv="Content-Security-Policy" content="([^"]+)"', self.src)
        self.assertIsNotNone(match, "CSP meta missing")
        csp = match.group(1)
        self.assertIn("default-src 'none'", csp)
        self.assertIn("connect-src https://n8n.tedton.hk", csp)
        self.assertIn("base-uri 'none'", csp)
        self.assertIn("form-action 'none'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("unsafe-eval", csp)
        # Every inline script/style hash in the CSP must match the page,
        # and every inline block must be covered by a hash.
        for tag, directive in (("script", "script-src"), ("style", "style-src")):
            blocks = re.findall(rf"^<{tag}>(.*?)</{tag}>", self.src, re.S | re.M)
            self.assertTrue(blocks, f"no inline <{tag}> found")
            for block in blocks:
                digest = base64.b64encode(
                    hashlib.sha256(block.encode("utf-8")).digest()).decode()
                self.assertIn(f"'sha256-{digest}'", csp,
                              f"{directive} hash mismatch for <{tag}>; "
                              "regenerate CSP after editing inline code")

    def test_referrer_policy(self):
        self.assertIn('<meta name="referrer" content="no-referrer">', self.src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
