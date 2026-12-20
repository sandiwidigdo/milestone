"""Repository hygiene (from SimIDE): code index current, no secrets, no huge lines."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(tool, *args):
    return subprocess.run([sys.executable, f"tools/{tool}.py", *args], cwd=ROOT, capture_output=True, text=True)


def test_code_index_current():
    r = run("code_index", "--check")
    assert r.returncode == 0, r.stdout


def test_no_secrets():
    r = run("secret_scan")
    assert r.returncode == 0, r.stdout


def test_no_long_lines():
    r = run("long_lines")
    assert r.returncode == 0, r.stdout
