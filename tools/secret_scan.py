#!/usr/bin/env python3
"""Secret scan (from SimIDE, pre-commit + tests): fail when a tracked or staged file holds something that looks
like a real credential. Offline, stdlib only.
  python3 tools/secret_scan.py            scan all tracked files (CI, QA S5.27)
  python3 tools/secret_scan.py --staged   scan files staged for commit (pre-commit hook)
"""

import re
import subprocess
import sys

PATTERNS = [
    ("telegram bot token", re.compile(r"\b[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}\b")),
    ("github token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("openai/anthropic style key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("aws access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "named secret value",
        re.compile(
            r"""["']?(?:bot_token|api_key|apikey|secret|password|access_token)["']?\s*[:=]\s*["'][A-Za-z0-9:_\-+/=]{20,}["']""", re.I
        ),
    ),
]
SKIP_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".icns", ".zip", ".hex", ".pdf", ".woff", ".woff2", ".ttf")
ALLOW = ("tools/secret_scan.py", "tests/test_secret_scan.py")


def tracked(staged):
    cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"] if staged else ["git", "ls-files"]
    return [f for f in subprocess.check_output(cmd, text=True).splitlines() if f and not f.endswith(SKIP_SUFFIX) and f not in ALLOW]


def scan_text(text):
    return [(name, m.group(0)) for name, rx in PATTERNS for m in rx.finditer(text)]


def main():
    hits = []
    for f in tracked("--staged" in sys.argv):
        try:
            with open(f, encoding="utf-8", errors="ignore") as fh:
                for no, line in enumerate(fh, 1):
                    for name, val in scan_text(line):
                        hits.append(f"{f}:{no}: {name} ({val[:6]}…)")
        except (FileNotFoundError, IsADirectoryError):
            continue
    if hits:
        print("secret scan: possible credentials (remove, rotate, gitignore the real file):\n  " + "\n  ".join(hits[:50]))
        sys.exit(1)
    print("secret scan OK")


if __name__ == "__main__":
    main()
