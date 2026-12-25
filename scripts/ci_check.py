#!/usr/bin/env python3
"""CI checks for n8n-file-store: secret scan + HTML checks + workflow pinning.

Standard library only, so the exact same logic runs locally and in CI:

    python3 scripts/ci_check.py            # tracked files + git history
    python3 scripts/ci_check.py --no-history

Exit code 0 = pass, 1 = at least one finding. Findings never print the
matched secret value, only file, line and rule name.
"""
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_TRACKED_BYTES = 10 * 1024 * 1024  # uploads must not land in git

# Pattern fragments are concatenated so this file does not match itself.
SECRET_RULES = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?" + r"PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bgh" + r"[pousr]_[A-Za-z0-9]{36,}\b")),
    ("github-fine-grained-pat", re.compile(r"\bgithub" + r"_pat_[A-Za-z0-9_]{20,}\b")),
    ("aws-access-key", re.compile(r"\bAK" + r"IA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox" + r"[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("google-api-key", re.compile(r"\bAI" + r"za[0-9A-Za-z_-]{35}\b")),
    ("openai-style-key", re.compile(r"\bsk" + r"-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    (
        "generic-secret-assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|token|password|passwd)\b\s*[:=]\s*"
            r"['\"](?!<|your[-_]|example|placeholder|changeme|xxx)[^'\"]{8,}['\"]"
        ),
    ),
]

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


def tracked_files():
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def scan_text(label, text, findings):
    for lineno, line in enumerate(text.splitlines(), 1):
        for name, pattern in SECRET_RULES:
            if pattern.search(line):
                findings.append(f"{label}:{lineno}: possible secret ({name})")


def scan_tracked(findings):
    for rel in tracked_files():
        path = ROOT / rel
        if not path.is_file():
            continue
        size = path.stat().st_size
        if size > MAX_TRACKED_BYTES:
            findings.append(
                f"{rel}: tracked file is {size} bytes "
                f"(limit {MAX_TRACKED_BYTES}); uploads belong in object storage, not git"
            )
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            findings.append(f"{rel}: not UTF-8 text; binary files must not be committed here")
            continue
        scan_text(rel, text, findings)


def scan_history(findings):
    """Scan added lines across all reachable history (fetch-depth: 0 in CI)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "log", "--all", "-p", "-U0",
             "--no-color", "--format=commit %H"],
            capture_output=True, text=True, timeout=120,
        ).stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        findings.append(f"history scan could not run: {exc}")
        return
    commit = "?"
    for line in out.splitlines():
        if line.startswith("commit "):
            commit = line.split()[1][:12]
        elif line.startswith("+") and not line.startswith("+++"):
            for name, pattern in SECRET_RULES:
                if pattern.search(line):
                    findings.append(
                        f"history {commit}: possible secret in added line ({name})"
                    )


class HtmlChecker(HTMLParser):
    def __init__(self, rel):
        super().__init__(convert_charrefs=True)
        self.rel = rel
        self.findings = []
        self.stack = []
        self.ids = []
        self.has_doctype = False
        self.html_lang = None
        self.has_charset = False
        self.has_viewport = False
        self.title_parts = []
        self.in_title = False

    def handle_decl(self, decl):
        if decl.strip().lower() == "doctype html":
            self.has_doctype = True

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "html":
            self.html_lang = attr.get("lang")
        elif tag == "meta":
            if attr.get("charset"):
                self.has_charset = True
            if attr.get("name") == "viewport":
                self.has_viewport = True
        elif tag == "title":
            self.in_title = True
        elif tag == "img" and not attr.get("alt"):
            self.findings.append(f"{self.rel}:{self.getpos()[0]}: <img> without alt")
        if tag == "a":
            href = attr.get("href") or ""
            if href.lower().startswith("javascript:"):
                self.findings.append(f"{self.rel}:{self.getpos()[0]}: javascript: href")
            if attr.get("target") == "_blank" and "noopener" not in (attr.get("rel") or ""):
                self.findings.append(
                    f"{self.rel}:{self.getpos()[0]}: target=_blank without rel=noopener"
                )
        for key in ("href", "src", "action"):
            value = attr.get(key) or ""
            if value.startswith("http://"):
                self.findings.append(
                    f"{self.rel}:{self.getpos()[0]}: insecure http:// in {key}"
                )
        if attr.get("id"):
            self.ids.append(attr["id"])
        if tag not in VOID_TAGS:
            self.stack.append((tag, self.getpos()[0]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in VOID_TAGS:
            return
        if not self.stack:
            self.findings.append(f"{self.rel}:{self.getpos()[0]}: stray </{tag}>")
        elif self.stack[-1][0] == tag:
            self.stack.pop()
        else:
            self.findings.append(
                f"{self.rel}:{self.getpos()[0]}: </{tag}> closes "
                f"<{self.stack[-1][0]}> opened at line {self.stack[-1][1]}"
            )
            # Resync so one mistake does not cascade.
            names = [t for t, _ in self.stack]
            if tag in names:
                while self.stack and self.stack[-1][0] != tag:
                    self.stack.pop()
                if self.stack:
                    self.stack.pop()

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)


def check_html(rel, text, findings):
    parser = HtmlChecker(rel)
    parser.feed(text)
    parser.close()
    findings.extend(parser.findings)
    if not parser.has_doctype:
        findings.append(f"{rel}: missing <!DOCTYPE html>")
    if not parser.html_lang:
        findings.append(f"{rel}: <html> missing lang")
    if not parser.has_charset:
        findings.append(f"{rel}: missing meta charset")
    if not parser.has_viewport:
        findings.append(f"{rel}: missing meta viewport")
    if not "".join(parser.title_parts).strip():
        findings.append(f"{rel}: missing or empty <title>")
    for tag, line in parser.stack:
        findings.append(f"{rel}:{line}: unclosed <{tag}>")
    seen = set()
    for element_id in parser.ids:
        if element_id in seen:
            findings.append(f"{rel}: duplicate id {element_id!r}")
        seen.add(element_id)
    for ref in re.findall(r"getElementById\(\s*['\"]([^'\"]+)['\"]\s*\)", text):
        if ref not in seen:
            findings.append(f"{rel}: getElementById({ref!r}) has no matching element id")


def check_workflows(findings):
    workflows = ROOT / ".github" / "workflows"
    if not workflows.is_dir():
        findings.append(".github/workflows: missing CI workflow directory")
        return
    for path in sorted(workflows.glob("*.y*ml")):
        rel = path.relative_to(ROOT).as_posix()
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            match = re.search(r"\buses:\s*(\S+)", line)
            if match and not match.group(1).startswith("./"):
                ref = match.group(1).rsplit("@", 1)[-1]
                if not re.fullmatch(r"[0-9a-f]{40}", ref):
                    findings.append(
                        f"{rel}:{lineno}: action not pinned to a full commit SHA"
                    )


def main():
    findings = []
    scan_tracked(findings)
    if "--no-history" not in sys.argv:
        scan_history(findings)
    for rel in tracked_files():
        if rel.lower().endswith((".html", ".htm")):
            check_html(rel, (ROOT / rel).read_text(encoding="utf-8"), findings)
    check_workflows(findings)
    if findings:
        print("CI checks FAILED:")
        for finding in findings:
            print(f"  - {finding}")
        return 1
    print("CI checks passed: secret scan, HTML checks, workflow SHA pinning.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
