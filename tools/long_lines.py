#!/usr/bin/env python3
"""Search hygiene (from SimIDE tools/long_lines.js): no tracked text line longer than LIMIT characters. A search hit prints
the whole line, so one huge data line floods an agent's search output. Put such data in its own file.

    python3 tools/long_lines.py   exit 0 = ok, 1 = long lines found
"""
import subprocess
import sys

LIMIT = 10000
SKIP_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".icns", ".zip", ".pdf", ".woff", ".woff2", ".ttf", ".xlsx", ".xlsm")


def main():
    hits = []
    for f in subprocess.check_output(["git", "ls-files"], text=True).splitlines():
        if f.endswith(SKIP_SUFFIX):
            continue
        try:
            with open(f, encoding="utf-8", errors="strict") as fh:
                for no, line in enumerate(fh, 1):
                    if len(line) > LIMIT:
                        hits.append(f"{f}:{no}: {len(line)} chars")
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
    if hits:
        print(f"long lines (> {LIMIT} chars):\n  " + "\n  ".join(hits[:30]))
        sys.exit(1)
    print("long lines OK")


if __name__ == "__main__":
    main()
