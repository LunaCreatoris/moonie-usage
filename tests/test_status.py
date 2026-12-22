"""status.py's output, the config that sets its language, and the skill that shows it."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
from conftest import NOW, limit, model_scope, report

import config
import reader
import status
import usage

HERE = Path(__file__).resolve().parents[1]
LOCALES = sorted(
    "ar_SA da_DK de_DE el_GR en_GB es_ES fi_FI fr_FR ga_IE hi_IN it_IT ja_JP ko_KR "
    "nb_NO nl_BE nl_NL pl_PL pt_PT sv_SE uk_UA vi_VN zh_CN zh_HK zh_TW".split()
)
WEEKLY_RESET = int(NOW + 3 * 24 * 3600)
FIVE_HOUR_RESET = int(NOW + 2 * 3600)


def failing(folder):
    raise RuntimeError("`claude` is not on the PATH")


def run(env, argv=(), version=None, fetch=failing):
    out = io.StringIO()
    assert status.main(list(argv), env=env, now=NOW, version=version, stdout=out, fetch=fetch) == 0
    return out.getvalue().splitlines()


def markdown(env):
    return run(env, ["--markdown"])


def store(env, percent=28.0, five_hour=None, scoped=(), extra=None, source="cli"):
    """A /usage record as the reader writes it, in the server's order: session, week, then scoped weeks."""
    week = {"used_percentage": percent, "resets_at": WEEKLY_RESET}
    session = None if five_hour is None else {"used_percentage": five_hour, "resets_at": FIVE_HOUR_RESET}
    rows = [] if session is None else [{"kind": "session", **session}]
    rows.append({"kind": "weekly_all", **week})
    for name, used in scoped:
        rows.append({"kind": "weekly_scoped", "scope": "model", "name": name, **week, "used_percentage": used})
    record = {
        "seven_day": week,
        "five_hour": session,
        "rows": rows,
        "no_five_hour": five_hour is None,
        "extra_usage": extra,
        "ignored_kinds": [],
        "source": source,
        "written_at": int(NOW) - 12,
    }
    reader.usage.write_atomic(reader.usage_path(env), record)


def clock(stamp):
    return datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M") + " (local time)"


def test_every_line_of_the_plain_view(env):
    store(env, 28.0)
    assert run(env) == [
        "five-hour: none on this plan",
        f"seven-day: 28%, resets {clock(WEEKLY_RESET)}",
        "reading: cached, 12 s old, from claude /usage",
    ]


def test_the_plain_view_shows_scoped_weeks_and_extra_usage(env):
    store(env, 28.0, scoped=[("Model A", 3.0)], extra={"used_credits": 250, "monthly_limit": None, "currency": "EUR"})
    lines = run(env)
    assert f"seven-day (Model A): 3%, resets {clock(WEEKLY_RESET)}" in lines
    assert "extra usage: 2.50 EUR (no cap of its own)" in lines


def test_a_plan_with_a_five_hour_window_shows_it(env):
    store(env, 28.0, five_hour=53.0)
    assert f"five-hour: 53%, resets {clock(FIVE_HOUR_RESET)}" in run(env)


def test_no_reading_says_unknown_and_why(env):
    assert run(env) == ["usage: unknown (`claude` is not on the PATH)"]


def test_a_failed_renewal_shows_the_last_good_reading_and_why(env):
    store(env, 28.0)
    stale = json.loads(reader.usage_path(env).read_text(encoding="utf-8"))
    reader.usage.write_atomic(reader.usage_path(env), {**stale, "written_at": int(NOW) - 600})
    lines = run(env)
    assert f"seven-day: 28%, resets {clock(WEEKLY_RESET)}" in lines
    assert lines[-1] == (
        "reading: last good reading, as this one failed: `claude` is not on the PATH, 600 s old, from claude /usage"
    )


def test_the_markdown_view_has_bars_its_source_and_no_diagnostics(env):
    store(env, 28.0)
    assert markdown(env) == [
        "## Usage",
        "",
        "**Week** " + "🟩" * 4 + "⬜" * 11 + " 28%  ",
        f"resets {datetime.fromtimestamp(WEEKLY_RESET):%Y-%m-%d %H:%M} (local time)",
        "",
        "*Source: /usage*",
    ]


def test_the_markdown_view_shows_every_row_in_the_servers_order(env):
    store(env, 28.0, five_hour=53.0, scoped=[("Model A", 3.0)])
    heads = [line for line in markdown(env) if line.startswith("**")]
    assert [line.split(" ")[0] for line in heads] == ["**Session**", "**Week**", "**Week"]
    assert heads[2].startswith("**Week (Model A)** " + "⬜" * 15 + " 3%")


def test_the_markdown_view_shows_extra_usage_only_when_enabled(env):
    store(env, 28.0, extra={"used_credits": 1234, "monthly_limit": 5000, "currency": "USD"})
    assert "**Extra usage:** 12.34 / 50.00 USD" in markdown(env)
    store(env, 28.0)
    assert not any("Extra" in line for line in markdown(env))


def test_the_markdown_view_names_the_status_line_as_its_source(env):
    store(env, 28.0, five_hour=10.0, source="statusline")
    assert markdown(env)[-1] == "*Source: status line*"


def test_a_row_without_reset_time_has_no_reset_line(env):
    store(env, 28.0)
    record = reader.usage.read(reader.usage_path(env))
    record["rows"][0]["resets_at"] = None
    reader.usage.write_atomic(reader.usage_path(env), record)
    lines = markdown(env)
    assert lines[2] == "**Week** " + "🟩" * 4 + "⬜" * 11 + " 28%"
    assert not any(line.startswith("resets") for line in lines)


def test_a_row_past_its_reset_is_unknown_in_the_markdown_view(env):
    store(env, 28.0, scoped=[("Model A", 3.0)])
    out = io.StringIO()
    later = {**env, "MOONIE_USAGE_CACHE": "1000000000"}
    status.main(["--markdown"], env=later, now=WEEKLY_RESET + 1, stdout=out, fetch=failing)
    lines = out.getvalue().splitlines()
    assert "**Week:** unknown" in lines and "**Week (Model A):** unknown" in lines


def test_the_markdown_view_names_kinds_it_left_out(env):
    store(env, 28.0)
    record = reader.usage.read(reader.usage_path(env))
    reader.usage.write_atomic(reader.usage_path(env), {**record, "ignored_kinds": ["monthly_all"]})
    assert "limit kinds this version does not know, left out: monthly_all" in markdown(env)


def test_the_markdown_view_shows_a_five_hour_window_as_the_session(env):
    store(env, 28.0, five_hour=80.0)
    text = "\n".join(markdown(env))
    assert "**Session** " + "🟨" * 12 + "⬜" * 3 + " 80%  " in text


def test_the_bars_turn_yellow_then_red_and_stop_at_full():
    assert status.bar(10) == "🟩" * 2 + "⬜" * 13
    assert status.bar(70).startswith("🟨")
    assert status.bar(95).startswith("🟥")
    assert status.bar(150) == "🟥" * 15


def test_the_markdown_view_says_why_a_reading_is_missing(env):
    # The note is escaped like a name, as it may quote the server: its backticks show as themselves.
    assert markdown(env) == ["## Usage", "", "\\`claude\\` is not on the PATH", "", "**Week:** unknown"]


def test_a_crash_still_prints_a_line_and_exits_zero(env, monkeypatch):
    def boom(*args):
        raise ValueError("boom")

    monkeypatch.setattr(reader, "current", boom)
    assert run(env) == ["usage: unknown (boom)"]


def test_an_old_python_prints_unknown_with_the_reason(env):
    (line,) = run(env, version=(3, 9))
    assert line.startswith("usage: unknown (") and "Python 3.10" in line and "Python 3.9" in line


def test_a_real_process_prints_a_line_and_exits_zero(env, tmp_path):
    store(env, 28.0)
    result = subprocess.run(
        [sys.executable, "-B", str(HERE / "status.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **env, "PYTHONIOENCODING": "utf-8", "MOONIE_USAGE_CACHE": "1000000000"},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "seven-day: 28%" in result.stdout


def test_no_view_shows_a_plan_name(env):
    store(env)
    assert not any(line.startswith(("plan:", "**Plan")) for line in [*markdown(env), *run(env)])


# --------------------------------------------------------------------------- the config


def run_config(env, *argv):
    out = io.StringIO()
    assert config.main(list(argv), env=env, stdout=out) == 0
    return out.getvalue().strip()


def test_config_saves_the_language_and_the_view_follows(env):
    store(env, 28.0)
    assert run_config(env) == "lang=en_GB"
    assert run_config(env, "--lang=fr") == "lang=fr_FR: saved"
    assert run_config(env) == "lang=fr_FR"
    text = "\n".join(markdown(env))
    assert text.startswith("## Consommation\n")
    assert "**Semaine**" in text and "(heure locale)" in text and "resets" not in text
    assert run_config(env, "--lang=en") == "lang=en_GB: saved"
    assert markdown(env)[0] == "## Usage"


def test_the_plain_view_stays_in_english_whatever_the_language(env):
    store(env)
    run_config(env, "--lang=fr")
    assert run(env)[1].startswith("seven-day: ")


@pytest.mark.parametrize("name", LOCALES)
def test_every_locale_can_be_chosen_and_shown(env, name):
    extra = {"used_credits": 250, "monthly_limit": None, "currency": "EUR"}
    store(env, 28.0, five_hour=53.0, scoped=[("Model A", 3.0)], extra=extra)
    assert run_config(env, f"--lang={name}") == f"lang={name}: saved"
    text = "\n".join(markdown(env))
    words = status.TEXT[name]
    assert text.startswith(f"## {words['title']}\n")
    assert f"**{words['week']}** " in text and f"**{words['session']}** " in text
    assert f"**{words['week']} (Model A)** " in text
    assert f"{words['resets']} " in text and f"({words['local']})" in text
    assert f"**{words['extra']}{words['colon']}** 2{words['decimal']}50 EUR ({words['no_cap']})" in text
    assert text.endswith(f"*{words['source']}{words['colon']} /usage*")


@pytest.mark.parametrize(
    ("short", "name"),
    [
        ("en", "en_GB"),
        ("nl", "nl_NL"),
        ("zh", "zh_CN"),
        ("fr", "fr_FR"),
        ("de", "de_DE"),
        ("ja", "ja_JP"),
        ("uk", "uk_UA"),
    ],
)
def test_a_short_name_means_one_locale(short, name):
    assert config.locale(short) == name


@pytest.mark.parametrize(
    "argv", [["--lang=xx"], ["--lang="], ["--lang=fr", "--lang=en"], ["fr"], ["--lang=FR"], ["--lang=_"]]
)
def test_config_refuses_anything_else_and_keeps_the_choice(env, argv):
    run_config(env, "--lang=fr")
    assert run_config(env, *argv) == f"not saved: use --lang= with one of {', '.join(LOCALES)}"
    assert run_config(env) == "lang=fr_FR"


@pytest.mark.parametrize(
    "content", ["not json", "[]", '{"lang": "xx"}', '{"lang": 3}', '{"lang": ["fr"]}', '{"lang": {}}']
)
def test_a_broken_config_falls_back_to_english(env, content):
    path = config.config_file(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    assert config.language(env) == "en_GB"
    assert run_config(env) == "lang=en_GB"


def test_the_locales_are_the_ones_asked_for():
    assert sorted(status.TEXT) == LOCALES


@pytest.mark.parametrize("name", LOCALES)
def test_every_locale_holds_the_same_words(name):
    words, base = status.TEXT[name], status.TEXT["en_GB"]
    assert words.keys() == base.keys()
    assert all(isinstance(value, str) and (value.strip() or key == "colon") for key, value in words.items())


def test_every_locale_but_english_translates_its_title():
    for name in LOCALES:
        if not name.startswith("en"):
            assert status.TEXT[name]["title"] != status.TEXT["en_GB"]["title"], name


def test_the_config_skill_runs_config_with_its_arguments_and_only_the_user_starts_it():
    text = (HERE / "skills" / "config" / "SKILL.md").read_text(encoding="utf-8")
    assert "disable-model-invocation: true" in text
    assert '  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/config.py" *)' in text
    assert 'python3 "${CLAUDE_PLUGIN_ROOT}/config.py" $ARGUMENTS' in text


# ---------------------------------------------------------------------------- the skill


def frontmatter() -> tuple[list[str], str]:
    text = (HERE / "skills" / "usage" / "SKILL.md").read_text(encoding="utf-8")
    _, head, body = text.split("---\n", 2)
    return head.splitlines(), body


def test_an_agent_can_invoke_the_usage_skill():
    head, _ = frontmatter()
    assert any(line.startswith("description: Read the plan's current usage") for line in head)
    assert not any(line.startswith("disable-model-invocation") for line in head)


@pytest.mark.parametrize(
    "command", ['python3 "${CLAUDE_PLUGIN_ROOT}/status.py"', 'py -3 "${CLAUDE_PLUGIN_ROOT}/status.py"']
)
def test_the_skill_runs_status_with_both_exact_rules_allowed(command):
    head, body = frontmatter()
    assert f"  - Bash({command} --markdown)" in head
    assert f"{command} --markdown" in body


def test_the_skill_shows_the_markdown_view_verbatim_outside_a_code_block():
    body = frontmatter()[1]
    assert "verbatim" in body and "outside any code block" in body


def test_the_plugin_has_no_hooks_and_only_its_two_skills():
    assert not (HERE / "hooks").exists()
    assert sorted(path.name for path in (HERE / "skills").iterdir()) == ["config", "usage"]


def test_the_plugin_manifest_pins_its_version():
    manifest = json.loads((HERE / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "moonie-usage"
    assert manifest["version"].count(".") == 2


# ------------------------------------------------------------- breaker: odd numbers and names


def store_rows(env, rows):
    """A record holding exactly these rows, written as the cache."""
    week = next((row for row in rows if row["kind"] == "weekly_all"), None)
    record = {
        "seven_day": None if week is None else {k: week[k] for k in ("used_percentage", "resets_at")},
        "five_hour": None,
        "rows": rows,
        "no_five_hour": True,
        "extra_usage": None,
        "ignored_kinds": [],
        "source": "cli",
        "written_at": int(NOW) - 12,
    }
    reader.usage.write_atomic(reader.usage_path(env), record)


def test_a_huge_percent_from_the_server_does_not_take_the_markdown_view_down(env):
    # Reproduction: percent 1e308 passes percent_of (finite, >= 0); bar() computes 1e308 * 15 = inf and round(inf)
    # raises OverflowError, so the whole view becomes "usage: unknown (cannot convert float infinity to integer)".
    week = usage_record(env, [limit("weekly_all", 1e308)])
    assert week is not None
    lines = markdown(env)
    assert not lines[0].startswith("usage: unknown"), lines
    assert lines[0] == "## Usage"


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_a_cached_percent_that_is_not_finite_does_not_take_the_markdown_view_down(env, bad):
    # Reproduction: a corrupted cache holds NaN or Infinity (json reads both); usage.live() checks the type only,
    # so bar() hits round(nan) / round(inf) and the whole view becomes "usage: unknown (cannot convert ...)".
    store_rows(env, [{"kind": "weekly_all", "used_percentage": bad, "resets_at": WEEKLY_RESET}])
    lines = markdown(env)
    assert lines[0] == "## Usage", lines
    assert "**Week:** unknown" in lines


def test_a_negative_zero_percent_is_not_shown_with_a_minus_sign(env):
    # Reproduction: percent -0.0 passes percent_of (-0.0 < 0 is false) and formats as "-0%" in both views.
    usage_record(env, [limit("weekly_all", -0.0)])
    assert not any("-0%" in line for line in markdown(env))
    assert not any("-0%" in line for line in run(env))


def test_a_reset_time_past_year_9999_in_local_time_does_not_take_the_views_down(env):
    # Reproduction: "9999-12-31T23:59:59-14:00" parses (UTC year 10000 as an epoch), and datetime.fromtimestamp()
    # then raises "year 10000 is out of range": both views print only "usage: unknown (year 10000 is out of range)".
    usage_record(env, [limit("session", 5), limit("weekly_all", 10, resets_at="9999-12-31T23:59:59-14:00")])
    for lines in (markdown(env), run(env)):
        assert not lines[0].startswith("usage: unknown"), lines


@pytest.mark.parametrize("name", ["Opus\n## injected", "Opus\r\nx", "Opus x"])
def test_a_scope_name_cannot_break_a_row_over_several_lines(env, name):
    # Reproduction: scope_name() only strips the ends, so a display_name with a newline inside reaches the views
    # and the markdown row "**Week (Opus" is followed by a new "## injected" heading line.
    usage_record(env, [limit("weekly_all", 10), limit("weekly_scoped", 5, scope=model_scope(name))])
    for lines in (markdown(env), run(env)):
        assert not any(line.startswith(("## injected", "x")) for line in lines), lines


def test_markdown_characters_in_a_scope_name_are_escaped(env):
    # Reproduction: a display_name "A** `b` |c" is pasted raw into "**Week (A** `b` |c)**", closing the bold early
    # and opening inline code in the skill's markdown view.
    usage_record(env, [limit("weekly_all", 10), limit("weekly_scoped", 5, scope=model_scope("A** `b` |c"))])
    row = next(line for line in markdown(env) if "(A" in line)
    assert "A** `b`" not in row, row
    assert "\\*\\*" in row and "\\`b\\`" in row, row


def test_an_unknown_kind_with_a_newline_cannot_break_the_markdown_view(env):
    # Reproduction: an unknown kind "bad\n## injected" is kept (cut at 64 characters only) and printed in the
    # "left out" diagnostic, which then spans two lines, the second one a markdown heading.
    usage_record(env, [limit("weekly_all", 10), limit("bad\n## injected", 5)])
    assert "## injected" not in markdown(env)


def usage_record(env, limits):
    """Parse a report of these rows as the reader does and store it as a 12 s old cached reading."""
    record = usage.record_from_report(report(limits), NOW - 12)
    reader.usage.write_atomic(reader.usage_path(env), record)
    return record


# ---------------------------------------------------------------------- round 2: text from the server in the notes


def bad_reset(folder):
    return {"report": report([limit("weekly_all", 10, resets_at="2030-01-18\n## injected `x` **y**")]), "cost": 0}


def error_result(folder):
    return usage.parse_stream(
        json.dumps({"type": "result", "subtype": "error", "is_error": True, "result": "failed\n## injected `x`"}) + "\n"
    )


@pytest.mark.parametrize("fetch", [bad_reset, error_result], ids=["resets_at", "error result"])
def test_server_text_in_a_note_cannot_break_either_view(env, fetch):
    # Repro: the note quotes the server: a resets_at that is not a time (cut at 40 characters) or the text of an
    # error result (cut at 200). Neither is put on one line nor escaped, as D8 does for names: the plain view's
    # "usage: unknown (...)" and the markdown diagnostic span two lines, the second one a markdown heading.
    for argv in (["--markdown"], []):
        lines = run(env, argv, fetch=fetch)
        assert not any(line.startswith("## injected") for line in lines), lines


def test_an_unknown_kind_that_is_only_invisible_characters_is_not_listed_as_an_empty_name(env):
    # Repro: an unknown kind made of zero-width characters cleans to "". It is still kept in ignored_kinds, so both
    # views list a kind with no name ("... does not know ()", "... left out: ").
    usage_record(env, [limit("weekly_all", 10), limit("​‍", 5)])
    for lines in (markdown(env), run(env)):
        listed = [line for line in lines if "does not know" in line]
        assert not any(line.rstrip().endswith(("()", ":")) for line in listed), listed


# ---------------------------------------------------------------------- round 3: text from the server in the notes


def test_a_cost_that_is_not_a_number_is_not_quoted_whole_in_the_note(env):
    # Repro: the result line's total_cost_usd is quoted raw in the note ("fresh, but the reading cost {cost} USD"),
    # with no check and no length cut, unlike the other server text quoted in notes (40 and 200 characters, D8). A
    # stream whose cost is a 100 000-character string puts all of it in the markdown view the skill repeats
    # verbatim into the conversation.
    def costly(folder):
        return {"report": report([limit("weekly_all", 10)]), "cost": "9" * 100_000}

    for argv in (["--markdown"], []):
        lines = run(env, argv, fetch=costly)
        assert max(map(len, lines)) < 1000, max(map(len, lines))


def test_an_html_entity_in_a_scope_name_shows_as_itself_in_the_markdown_view(env):
    # Repro: escape() leaves "&" as it is, so a display_name "AT&amp;T" is rendered by markdown (CommonMark decodes
    # entity references in text) as "AT&T": the name does not show as itself, which D8 promises for every name.
    usage_record(env, [limit("weekly_all", 10), limit("weekly_scoped", 5, scope=model_scope("AT&amp;T"))])
    row = next(line for line in markdown(env) if "(AT" in line)
    assert "&amp;" not in row.replace("\\&amp;", ""), row
