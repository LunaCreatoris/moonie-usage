"""changelog_check.py: the version history pages follow their format, and match the git tags and the pinned version."""

import subprocess
from pathlib import Path

import pytest

import changelog_check
from changelog_check import ChangelogError, check, main, read_tags, read_version

ROOT = Path(__file__).resolve().parent.parent

GOOD_EN = """---
title: Changelog
description: What each version brings.
order: 6
---

Newest first, with `<code>` allowed in code spans.

## Unreleased {#unreleased}

### New {#unreleased-new}

- Coming soon.

## 1.1.0 - 2026-12-11 {#v1-1-0}

### Breaking {#v1-1-0-breaking}

- Do this.

### New {#v1-1-0-new}

- A thing.

```text
## not a heading inside a fence
```

## 1.0.0 - 2026-12-01 {#v1-0-0}

### Fixed {#v1-0-0-fixed}

- A fix.
"""


def to_fr(text: str) -> str:
    """The same page with the French titles."""
    return (
        text.replace("title: Changelog", "title: Journal des versions")
        .replace("## Unreleased {", "## Pas encore publié {")
        .replace("### Breaking", "### Changements incompatibles")
        .replace("### New", "### Nouveautés")
        .replace("### Fixed", "### Corrections")
    )


GOOD_FR = to_fr(GOOD_EN)


def index(status: str) -> str:
    return f"---\ntitle: App\ndescription: An app.\nstatus: {status}\ngithub: https://example.org\norder: 1\n---\n"


def make_guide(tmp_path: Path, en: str = GOOD_EN, fr: str | None = None, status: str = "Version 1.1.0") -> Path:
    pages = {"en": en, "fr": GOOD_FR if fr is None else fr}
    for language, text in pages.items():
        folder = tmp_path / language
        folder.mkdir(parents=True)
        (folder / "changelog.md").write_text(text, encoding="utf-8")
        (folder / "index.md").write_text(index(status), encoding="utf-8")
    return tmp_path


def both(guide_text: str, tmp_path: Path, tags: list[str], status: str = "Version 1.1.0") -> list[str]:
    """Check the same English text in both languages, French titles swapped in."""
    return check(make_guide(tmp_path, guide_text, to_fr(guide_text), status), tags)


def test_a_good_page_passes(tmp_path):
    assert check(make_guide(tmp_path), ["v1.0.0", "v1.1.0", "not-a-release"]) == []


def test_sections_older_than_the_oldest_tag_are_exempt(tmp_path):
    assert check(make_guide(tmp_path), ["v1.1.0"]) == []


def test_the_real_guide_is_well_formed():
    # The real tags are checked by `just changelog-check`; here, each dated section from 1.0.0 on (the first version
    # released from this repository) is taken as tagged, so the test does not depend on the clone's tags
    sections, errors = changelog_check.parse(ROOT / "wiki" / "guide" / "en" / "changelog.md", "en")
    assert errors == []
    tags = [f"v{changelog_check.show(s.version)}" for s in sections if s.version is not None and s.version >= (1, 0, 0)]
    assert tags, "the guide should date version 1.0.0 or a later one"
    assert check(ROOT / "wiki" / "guide", tags, read_version(ROOT / ".claude-plugin" / "plugin.json")) == []


def test_the_real_guide_has_the_french_changelog_too():
    assert "fr" in changelog_check.discover_languages(ROOT / "wiki" / "guide")


def test_languages_must_share_sections_and_groups(tmp_path):
    fr = GOOD_FR.replace("### Corrections {#v1-0-0-fixed}", "### Nouveautés {#v1-0-0-new}")
    errors = check(make_guide(tmp_path, fr=fr), ["v1.0.0", "v1.1.0"])
    assert any("does not hold the same sections" in error for error in errors)


def test_a_section_missing_in_one_language_fails(tmp_path):
    fr = GOOD_FR.replace(
        "## Pas encore publié {#unreleased}\n\n### Nouveautés {#unreleased-new}\n\n- Coming soon.\n", ""
    )
    errors = check(make_guide(tmp_path, fr=fr), ["v1.0.0", "v1.1.0"])
    assert any("does not hold the same sections" in error for error in errors)


def test_unreleased_must_come_first(tmp_path):
    block = "## Unreleased {#unreleased}\n\n### New {#unreleased-new}\n\n- Coming soon.\n\n"
    text = GOOD_EN.replace(block, "").replace("## 1.0.0 - 2026-12-01", block + "## 1.0.0 - 2026-12-01")
    assert any("Unreleased must be the first" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


def test_versions_must_go_newest_first(tmp_path):
    text = GOOD_EN.replace("1.1.0 - 2026-12-11 {#v1-1-0}", "0.9.0 - 2026-12-11 {#v0-9-0}").replace("v1-1-0-", "v0-9-0-")
    errors = both(text, tmp_path, ["v0.9.0", "v1.0.0"], status="Version 1.0.0")
    assert any("versions go newest first" in error for error in errors)


def test_dates_must_go_newest_first(tmp_path):
    text = GOOD_EN.replace("1.1.0 - 2026-12-11", "1.1.0 - 2026-11-30")
    assert any("dates go newest first" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


def test_two_releases_may_share_a_day(tmp_path):
    text = GOOD_EN.replace("1.1.0 - 2026-12-11", "1.1.0 - 2026-12-01")
    assert both(text, tmp_path, ["v1.0.0", "v1.1.0"]) == []


def test_a_date_must_be_real(tmp_path):
    text = GOOD_EN.replace("2026-12-11", "2026-02-30")
    assert any("not a real date" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


def test_the_anchor_must_match_the_version(tmp_path):
    text = GOOD_EN.replace("{#v1-0-0}", "{#first}").replace("v1-0-0-fixed", "first-fixed")
    assert any("needs the anchor {#v1-0-0}" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


def test_a_section_title_must_be_a_version_and_date(tmp_path):
    text = GOOD_EN.replace("## 1.0.0 - 2026-12-01 {#v1-0-0}", "## Old times {#v1-0-0}")
    assert any("not 'Old times'" in error for error in both(text, tmp_path, ["v1.1.0"]))


def test_only_breaking_new_and_fixed_groups(tmp_path):
    text = GOOD_EN.replace("### Fixed {#v1-0-0-fixed}", "### Changed {#v1-0-0-changed}")
    assert any("is not one of" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


def test_a_group_takes_its_language_title(tmp_path):
    fr = GOOD_FR.replace("### Corrections", "### Fixed")
    errors = check(make_guide(tmp_path, fr=fr), ["v1.0.0", "v1.1.0"])
    assert any("titled 'Corrections' in fr" in error for error in errors)


def test_a_group_appears_once_per_section(tmp_path):
    text = GOOD_EN.replace("### New {#v1-1-0-new}", "### Breaking {#v1-1-0-breaking}")
    assert any("appears twice" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


def test_a_group_needs_a_section(tmp_path):
    text = GOOD_EN.replace("Newest first,", "### New {#new}\n\nNewest first,")
    assert any("outside a version section" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


@pytest.mark.parametrize("line", ["## Notes", "#### Deep {#deep}", "# Title {#title}", "### Notes {#notes}"])
def test_other_headings_fail(tmp_path, line):
    text = GOOD_EN.replace("- A fix.", f"- A fix.\n\n{line}")
    assert both(text, tmp_path, ["v1.0.0", "v1.1.0"])


def test_a_different_date_in_one_language_fails(tmp_path):
    fr = GOOD_FR.replace("## 1.0.0 - 2026-12-01", "## 1.0.0 - 2026-11-30")
    errors = check(make_guide(tmp_path, fr=fr), ["v1.0.0", "v1.1.0"])
    assert any("does not hold the same sections" in error and "2026-11-30" in error for error in errors)


def test_the_unreleased_title_follows_the_language(tmp_path):
    fr = GOOD_FR.replace("## Pas encore publié {", "## Unreleased {")
    errors = check(make_guide(tmp_path, fr=fr), ["v1.0.0", "v1.1.0"])
    assert any("titled 'Pas encore publié' in fr" in error for error in errors)
    en = GOOD_EN.replace("## Unreleased {", "## Pas encore publié {")
    errors = check(make_guide(tmp_path / "x", en=en), ["v1.0.0", "v1.1.0"])
    assert any("titled 'Unreleased' in en" in error for error in errors)


def test_groups_go_breaking_new_fixed(tmp_path):
    text = GOOD_EN.replace(
        "### Breaking {#v1-1-0-breaking}\n\n- Do this.\n\n### New {#v1-1-0-new}\n\n- A thing.\n",
        "### New {#v1-1-0-new}\n\n- A thing.\n\n### Breaking {#v1-1-0-breaking}\n\n- Do this.\n",
    )
    assert any("breaking, new, fixed" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


def test_a_section_needs_a_group(tmp_path):
    text = GOOD_EN.replace("### New {#unreleased-new}\n\n- Coming soon.\n\n", "")
    assert any("unreleased has no group" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


@pytest.mark.parametrize("html", ["<br>", "</p>", "<details>", 'a <span class="x">b</span>'])
def test_raw_html_fails(tmp_path, html):
    text = GOOD_EN.replace("- A fix.", f"- A fix. {html}")
    assert any("raw HTML" in error for error in both(text, tmp_path, ["v1.0.0", "v1.1.0"]))


@pytest.mark.parametrize("line", ["a < b", "`<b>` in code", "1 <2"])
def test_text_that_is_not_html_passes(tmp_path, line):
    text = GOOD_EN.replace("- A fix.", f"- A fix, {line}.")
    assert both(text, tmp_path, ["v1.0.0", "v1.1.0"]) == []


def test_html_inside_a_fence_passes(tmp_path):
    text = GOOD_EN.replace("## not a heading inside a fence", "<div>fenced</div>")
    assert both(text, tmp_path, ["v1.0.0", "v1.1.0"]) == []


def test_a_tilde_fence_is_code_too(tmp_path):
    fenced = "~~~text\n# not an h1 inside a fence\n<div>fenced</div>\n~~~"
    text = GOOD_EN.replace("```text\n## not a heading inside a fence\n```", fenced)
    assert fenced in text
    assert both(text, tmp_path, ["v1.0.0", "v1.1.0"]) == []


def test_a_fence_closes_only_with_its_own_marker(tmp_path):
    fenced = "~~~text\n```\n# still inside the fence\n~~~"
    text = GOOD_EN.replace("```text\n## not a heading inside a fence\n```", fenced)
    assert both(text, tmp_path, ["v1.0.0", "v1.1.0"]) == []


def test_the_page_title_follows_the_language(tmp_path):
    fr = GOOD_FR.replace("title: Journal des versions", "title: Changelog")
    errors = check(make_guide(tmp_path, fr=fr), ["v1.0.0", "v1.1.0"])
    assert any("fr/changelog.md: the title is 'Journal des versions' in fr, not 'Changelog'" in e for e in errors)
    en = GOOD_EN.replace("title: Changelog", "title: Version history")
    errors = check(make_guide(tmp_path / "x", en=en), ["v1.0.0", "v1.1.0"])
    assert any("the title is 'Changelog' in en" in error for error in errors)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("---\ntitle: Changelog", "title: Changelog", "front matter"),
        ("order: 6\n", "order: 6\nstatus: x\n", "unknown front matter key 'status'"),
        ("order: 6\n", "order: 6\nnot a pair\n", "not a one-line 'key: value'"),
        ("order: 6\n---\n", "order: 6\n", "front matter"),
    ],
)
def test_the_front_matter_is_checked(tmp_path, old, new, message):
    text = GOOD_EN.replace(old, new, 1)
    errors = both(text, tmp_path, ["v1.0.0", "v1.1.0"])
    assert any(message in error for error in errors), errors


def test_languages_are_discovered(tmp_path):
    guide = make_guide(tmp_path)
    (guide / "de").mkdir()
    (guide / "de" / "index.md").write_text(index("Version 1.1.0"), encoding="utf-8")
    errors = check(guide, ["v1.0.0", "v1.1.0"])
    assert "de/changelog.md is missing" in errors
    (guide / "de" / "changelog.md").write_text(GOOD_EN, encoding="utf-8")
    assert "no titles known for de" in " ".join(check(guide, ["v1.0.0", "v1.1.0"]))


def test_a_folder_with_neither_page_is_not_a_language(tmp_path):
    guide = make_guide(tmp_path)
    (guide / "assets").mkdir()
    (guide / "assets" / "picture.md").write_text("x", encoding="utf-8")
    assert check(guide, ["v1.0.0", "v1.1.0"]) == []


def test_a_language_with_only_its_changelog_is_checked_but_has_no_status(tmp_path):
    guide = make_guide(tmp_path)
    (guide / "fr" / "index.md").unlink()
    assert check(guide, ["v1.0.0", "v1.1.0"]) == []
    (guide / "fr" / "changelog.md").write_text(GOOD_FR.replace("### Corrections", "### Fixed"), encoding="utf-8")
    assert any("titled 'Corrections' in fr" in error for error in check(guide, ["v1.0.0", "v1.1.0"]))


def test_every_tag_has_a_section(tmp_path):
    errors = check(make_guide(tmp_path), ["v1.0.0", "v1.1.0", "v1.2.0"])
    assert "tag v1.2.0 has no section in en/changelog.md" in errors


def test_every_section_from_the_oldest_tag_has_its_tag(tmp_path):
    errors = check(make_guide(tmp_path), ["v1.0.0"])
    assert "section 1.1.0 has no tag v1.1.0" in errors


def test_the_index_status_names_the_latest_tag(tmp_path):
    errors = check(make_guide(tmp_path, status="Version 1.0.0"), ["v1.0.0", "v1.1.0"])
    assert "en/index.md: status is 'Version 1.0.0', expected 'Version 1.1.0'" in errors
    assert "fr/index.md: status is 'Version 1.0.0', expected 'Version 1.1.0'" in errors


NO_RELEASE = """---
title: Changelog
description: What each version brings.
order: 6
---

## Unreleased {#unreleased}

### New {#unreleased-new}

- A thing.
"""


def test_no_tag_allows_only_unreleased(tmp_path):
    assert both(NO_RELEASE, tmp_path, [], status="Unreleased") == []


def test_no_tag_needs_the_unreleased_status(tmp_path):
    errors = both(NO_RELEASE, tmp_path, [], status="Version 1.0.0")
    assert "en/index.md: status is 'Version 1.0.0', expected 'Unreleased'" in errors


def test_with_no_tag_dated_sections_predate_the_repository(tmp_path):
    # The plugin was released from another repository first: its old versions have no tag here.
    assert check(make_guide(tmp_path, status="Unreleased"), []) == []


def test_with_no_tag_the_status_stays_unreleased_even_with_dated_sections(tmp_path):
    errors = check(make_guide(tmp_path, status="Version 1.1.0"), [])
    assert "en/index.md: status is 'Version 1.1.0', expected 'Unreleased'" in errors


@pytest.mark.parametrize("version", ["1.2.0", "2.0.0", "1.1.1"])
def test_the_pinned_version_is_above_the_latest_section_while_unreleased_is_open(tmp_path, version):
    assert check(make_guide(tmp_path), ["v1.0.0", "v1.1.0"], version) == []


@pytest.mark.parametrize("version", ["1.1.0", "1.0.0", "0.9.9"])
def test_a_pinned_version_not_bumped_for_unreleased_fails(tmp_path, version):
    errors = check(make_guide(tmp_path), ["v1.0.0", "v1.1.0"], version)
    assert any("bump it for the next release" in error for error in errors)


def test_with_no_unreleased_the_pinned_version_is_the_latest_section(tmp_path):
    block = "## Unreleased {#unreleased}\n\n### New {#unreleased-new}\n\n- Coming soon.\n\n"
    text = GOOD_EN.replace(block, "")
    assert block not in text
    guide = make_guide(tmp_path, text, to_fr(text))
    assert check(guide, ["v1.0.0", "v1.1.0"], "1.1.0") == []
    assert "plugin.json: version 1.2.0 is not the latest section, 1.1.0" in check(guide, ["v1.0.0", "v1.1.0"], "1.2.0")


def test_a_pinned_version_with_no_section_at_all_fails(tmp_path):
    empty = NO_RELEASE.replace("## Unreleased {#unreleased}\n\n### New {#unreleased-new}\n\n- A thing.\n", "")
    errors = check(make_guide(tmp_path, empty, to_fr(empty), status="Unreleased"), [], "1.0.0")
    assert "plugin.json: version 1.0.0 has no section in en/changelog.md" in errors


def test_with_only_unreleased_any_pinned_version_is_the_next_release(tmp_path):
    assert both(NO_RELEASE, tmp_path, [], status="Unreleased") == []
    assert check(tmp_path, [], "0.1.0") == []


def test_a_pinned_version_must_be_three_numbers(tmp_path):
    assert "plugin.json: version '1.0' is not X.Y.Z" in check(make_guide(tmp_path), ["v1.0.0", "v1.1.0"], "1.0")


def test_the_version_is_read_from_the_manifest(tmp_path):
    manifest = tmp_path / "plugin.json"
    manifest.write_text('{"name": "x", "version": "1.2.3"}', encoding="utf-8")
    assert read_version(manifest) == "1.2.3"
    manifest.write_text('{"name": "x"}', encoding="utf-8")
    with pytest.raises(ChangelogError, match="no version string"):
        read_version(manifest)
    manifest.write_text("not json", encoding="utf-8")
    with pytest.raises(ChangelogError, match="cannot read the version"):
        read_version(manifest)
    with pytest.raises(ChangelogError, match="cannot read the version"):
        read_version(tmp_path / "missing.json")


def test_a_missing_page_fails(tmp_path):
    guide = make_guide(tmp_path)
    (guide / "fr" / "changelog.md").unlink()
    assert "fr/changelog.md is missing" in check(guide, ["v1.0.0", "v1.1.0"])


def test_tags_come_from_the_variable_when_set(monkeypatch):
    monkeypatch.setenv("CHANGELOG_TAGS", "v1.0.0\nv1.1.0 other")
    assert read_tags() == ["v1.0.0", "v1.1.0", "other"]
    monkeypatch.setenv("CHANGELOG_TAGS", "")
    assert read_tags() == []


def test_tags_come_from_git_otherwise(monkeypatch):
    monkeypatch.delenv("CHANGELOG_TAGS", raising=False)
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="v1.0.0\nv1.1.0\n", stderr="")

    monkeypatch.setattr(changelog_check.subprocess, "run", fake_run)
    assert read_tags() == ["v1.0.0", "v1.1.0"]
    assert calls == [["git", "tag", "--list"]]


def test_a_missing_git_fails_clearly(monkeypatch, capsys):
    monkeypatch.delenv("CHANGELOG_TAGS", raising=False)

    def no_git(command, **kwargs):
        raise FileNotFoundError(command[0])

    monkeypatch.setattr(changelog_check.subprocess, "run", no_git)
    with pytest.raises(ChangelogError, match="git is not installed"):
        read_tags()
    assert main([]) == 2
    assert "git is not installed" in capsys.readouterr().err


def test_a_failing_git_fails_clearly(monkeypatch):
    monkeypatch.delenv("CHANGELOG_TAGS", raising=False)
    monkeypatch.setattr(
        changelog_check.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 128, stdout="", stderr="not a git repository"),
    )
    with pytest.raises(ChangelogError, match="not a git repository"):
        read_tags()


def test_main_reports_each_error(tmp_path, monkeypatch, capsys):
    guide = make_guide(tmp_path / "guide")
    manifest = tmp_path / "plugin.json"
    manifest.write_text('{"version": "1.2.0"}', encoding="utf-8")
    monkeypatch.setenv("CHANGELOG_TAGS", "v1.0.0 v1.1.0")
    assert main(["--guide", str(guide), "--manifest", str(manifest)]) == 0
    monkeypatch.setenv("CHANGELOG_TAGS", "v1.0.0 v1.1.0 v1.2.0")
    assert main(["--guide", str(guide), "--manifest", str(manifest)]) == 1
    assert "tag v1.2.0 has no section" in capsys.readouterr().err


def test_main_stops_on_an_unreadable_manifest(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CHANGELOG_TAGS", "")
    assert main(["--guide", str(make_guide(tmp_path / "guide")), "--manifest", str(tmp_path / "none.json")]) == 2
    assert "cannot read the version" in capsys.readouterr().err
