"""Issues #1, #2, #5 - the lesson-9 documents exist and keep their structure."""
import re

from conftest import REPO


def headings(name):
    return re.findall(r"^## (.+)$", (REPO / name).read_text(encoding="utf-8"), flags=re.M)


def test_spec_has_the_seven_sections():
    assert [h.split(". ", 1)[-1] for h in headings("spec.md")] == ["Users", "Jobs", "Not in v1", "Speed", "Data", "Limits", "Done"]


def test_architecture_has_the_eight_sections():
    assert headings("architecture.md") == ["Components", "Flows", "Storage", "Model", "Limits", "Hosting", "Secrets", "Decisions"]


def test_claude_md_is_one_line():
    lines = (REPO / "CLAUDE.md").read_text(encoding="utf-8").strip().splitlines()
    assert lines == ["Read practice.md, spec.md and architecture.md before any change."]


def test_practice_has_eight_steps_and_never_list():
    text = (REPO / "practice.md").read_text(encoding="utf-8")
    assert len(re.findall(r"^\d\. ", text, flags=re.M)) == 8
    assert text.count("**Never**") >= 4


def test_limits_in_spec_match_config(cfg):
    spec = (REPO / "spec.md").read_text(encoding="utf-8")
    for key in ("per_sender_per_hour", "max_runs_per_day", "daily_usd_cap", "sdk_max_retries",
                "max_attachments", "max_attachment_chars", "max_body_chars"):
        assert f"limits.{key}" in spec, key
    assert f"**{cfg['limits']['per_sender_per_hour']}**" in spec
    assert f"**{int(cfg['limits']['daily_usd_cap'])} $**" in spec


def test_readme_links_the_lesson9_files():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    for f in ("spec.md", "architecture.md", "practice.md", "CLAUDE.md", "evals", "ci.yml", "requirements.txt"):
        assert f in readme, f
