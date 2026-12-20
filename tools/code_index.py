#!/usr/bin/env python3
"""Code index generator: writes docs/CODE_INDEX.md so agents find a function, route, table or UI element without
reading whole files (idea from SimIDE tools/build_code_index.js). Standard library only, deterministic output.

    python3 tools/code_index.py           # (re)write docs/CODE_INDEX.md
    python3 tools/code_index.py --check   # exit 1 when it is missing or stale (tests run this)

Per file: its purpose (first docstring / comment line) and a list `file:line  kind  name — summary`.
Kinds: def / class / method (Python), route (HTTP endpoint), table (SQL create table), fn (JavaScript),
id (HTML dialog / section / view id), heading (HTML h1-h3).
"""
import ast
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "CODE_INDEX.md")
# Repository-specific: which files, in which order. Edit these two lines when copying the tool to another repo.
TITLE = "Milestone"
GROUPS = [("Server (Python)", ["milestone/*.py"]), ("Web front-end", ["static/*.html", "static/*.js"]),
          ("Tools", ["tools/*.py"]), ("Tests", ["tests/*.py"])]

ROUTE_DECOR = re.compile(r"""@app\.(get|post|put|patch|delete|websocket)\(\s*["']([^"']+)""")
ROUTE_TUPLE = re.compile(r"""\(\s*["'](GET|POST|PUT|PATCH|DELETE)["']\s*,\s*["'](/[^"']*)["']\s*\)\s*:\s*([A-Za-z_][\w.]*)""")
TABLE = re.compile(r"create table if not exists (\w+)\s*\(", re.I)
ALTER = re.compile(r"alter table (\w+) add column if not exists (\w+)", re.I)
JS_FN = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(|"
                   r"^\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)")
HTML_ID = re.compile(r"<(dialog|section|main|nav|form|template)\b[^>]*\bid=\"([^\"]+)\"", re.I)
HTML_H = re.compile(r"<h([1-3])\b[^>]*>(.*?)</h\1>", re.I)
TAG = re.compile(r"<[^>]+>")


def short(text, n=90):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def py_entries(rel, src):
    out, purpose = [], ""
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return f"(syntax error: {e.msg})", []
    purpose = short((ast.get_docstring(tree) or "").split("\n\n")[0], 160)

    def doc(node):
        return short((ast.get_docstring(node) or "").split("\n")[0])

    def walk(body, prefix="", depth=0):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method" if prefix else ("def" if depth == 0 else "def·")
                out.append((node.lineno, kind, prefix + node.name, doc(node)))
                if depth == 0 and not prefix:  # routes defined inside create_app() and similar
                    walk(node.body, "", depth + 1)
            elif isinstance(node, ast.ClassDef):
                out.append((node.lineno, "class", node.name, doc(node)))
                walk(node.body, node.name + ".", depth + 1)
    walk(tree.body)
    lines = src.splitlines()
    for no, line in enumerate(lines, 1):
        for m in ROUTE_DECOR.finditer(line):
            out.append((no, "route", f"{m.group(1).upper()} {m.group(2)}", ""))
        for m in ROUTE_TUPLE.finditer(line):
            out.append((no, "route", f"{m.group(1)} {m.group(2)}", f"→ {m.group(3)}"))
        for m in TABLE.finditer(line):
            cols = []
            rest = " ".join(lines[no - 1: no + 8])[m.end():]
            depth, buf = 1, ""
            for ch in rest:
                depth += ch == "("
                depth -= ch == ")"
                if depth == 0:
                    break
                buf += ch
            buf = re.sub(r"'[^']*'", "''", buf)  # defaults may hold commas
            for part in re.split(r",(?![^(]*\))", buf):
                w = part.strip().split()
                if w and w[0].lower() not in ("primary", "unique", "foreign", "check", "constraint"):
                    cols.append(w[0])
            out.append((no, "table", m.group(1), ", ".join(cols)))
        for m in ALTER.finditer(line):
            out.append((no, "table", m.group(1), f"+ column {m.group(2)}"))
    return purpose, out


def js_entries(rel, src):
    lines = src.splitlines()
    purpose = ""
    for line in lines[:8]:
        s = line.strip().lstrip("/*").strip()
        if s and not s.startswith(("use strict", '"use strict"')):
            purpose = short(s, 160)
            break
    out = []
    for no, line in enumerate(lines, 1):
        m = JS_FN.match(line)
        if m:
            out.append((no, "fn", m.group(1) or m.group(2), ""))
    return purpose, out


def html_entries(rel, src):
    out = []
    for no, line in enumerate(src.splitlines(), 1):
        for m in HTML_ID.finditer(line):
            out.append((no, "id", f"{m.group(1).lower()}#{m.group(2)}", ""))
        for m in HTML_H.finditer(line):
            out.append((no, "heading", short(TAG.sub("", m.group(2)), 70), ""))
    t = re.search(r"<title>(.*?)</title>", src, re.I | re.S)
    return short(t.group(1)) if t else "", out


def build():
    parts = [f"# {TITLE} — Code Index (auto-generated)", "",
             "> **Do not edit by hand.** Generated by `python3 tools/code_index.py`; the tests fail when it is stale.",
             "> Search this file for a name to get `file:line`, then open only those lines.",
             "> Kinds: `def` function · `def·` nested function · `class` · `method` · `route` HTTP endpoint · "
             "`table` SQL table (columns) · `fn` JavaScript function · `id` HTML dialog/section · `heading` HTML h1–h3.", ""]
    for gi, (group, pats) in enumerate(GROUPS, 1):
        files = sorted({os.path.relpath(p, ROOT) for pat in pats for p in glob.glob(os.path.join(ROOT, pat))})
        if not files:
            continue
        parts += [f"## {gi}. {group}", ""]
        for rel in files:
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                src = f.read()
            fn = py_entries if rel.endswith(".py") else js_entries if rel.endswith(".js") else html_entries
            purpose, entries = fn(rel, src)
            parts.append(f"### `{rel}` — {src.count(chr(10)) + (not src.endswith(chr(10)) and bool(src))} lines")
            parts.append("")
            if purpose:
                parts += [purpose, ""]
            if entries:
                w = max(len(f"{rel}:{e[0]}") for e in entries)
                parts.append("```text")
                for no, kind, name, summ in sorted(entries):
                    parts.append(f"{f'{rel}:{no}'.ljust(w)}  {kind.ljust(7)} {name}{' — ' + summ if summ else ''}".rstrip())
                parts += ["```", ""]
    return "\n".join(parts).rstrip() + "\n"


def main():
    text = build()
    if "--check" in sys.argv:
        cur = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""
        if cur != text:
            print("docs/CODE_INDEX.md is stale: run python3 tools/code_index.py")
            sys.exit(1)
        print("code index OK")
        return
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"wrote {os.path.relpath(OUT, ROOT)} ({text.count(chr(10))} lines)")


if __name__ == "__main__":
    main()
