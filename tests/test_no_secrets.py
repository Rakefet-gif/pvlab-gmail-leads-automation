"""spec §7 D12: no API key in any tracked file, and .env is ignored by git.
CI additionally scans the full git history (see .github/workflows/ci.yml)."""
import re
import subprocess

from conftest import REPO

# a real Anthropic key: the prefix followed by a long token (the bare prefix in docs is fine)
PATTERN = re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")


def tracked_files():
    out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    return [REPO / p for p in out.splitlines()]


def test_d12_no_api_key_in_tracked_files():
    hits = []
    for f in tracked_files():
        if f.suffix in {".docx", ".png", ".pdf", ".zip"} or not f.is_file():
            continue
        if PATTERN.search(f.read_text(encoding="utf-8", errors="ignore")):
            hits.append(str(f.relative_to(REPO)))
    assert hits == [], f"possible API key in: {hits}"


def test_d12_env_is_ignored():
    r = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=REPO)
    assert r.returncode == 0, ".env must be in .gitignore"


def test_env_example_has_names_only():
    for line in (REPO / ".env.example").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            name, _, value = line.partition("=")
            assert value == "", f"{name} has a value in .env.example"


def test_pattern_catches_a_key_shaped_string():
    fake = "sk-ant-" + "api03-" + "x" * 30
    assert PATTERN.search(fake) and not PATTERN.search("grep sk-ant in docs")
