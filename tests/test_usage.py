"""usage.py: the /usage stream and its report, parsed strictly, and the plain description of a record."""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from conftest import NOW, RESET_ISO, limit, model_scope, report, stream

import usage

RESET = int(datetime.fromisoformat(RESET_ISO).timestamp())


def record_of(limits, extra=None):
    return usage.record_from_report(report(limits, extra), NOW)


# ------------------------------------------------------------------------- the stream


def test_a_good_stream_gives_its_report_and_cost():
    found = usage.parse_stream(stream(report([limit("weekly_all", 10)]), cost=0))
    assert found["cost"] == 0
    assert found["report"]["rate_limits"]["limits"][0]["percent"] == 10


def test_blank_lines_are_skipped():
    assert usage.parse_stream("\n\n" + stream(report([limit("weekly_all", 10)])) + "\n")["report"]


def test_a_stream_without_a_report_says_a_claude_ai_login_is_needed():
    with pytest.raises(RuntimeError, match="needs a claude.ai login that shows the plan"):
        usage.parse_stream(stream())


def test_a_null_usage_report_counts_as_none():
    with pytest.raises(RuntimeError, match="needs a claude.ai login"):
        usage.parse_stream(stream(None))


def test_an_empty_stream_has_no_report():
    with pytest.raises(RuntimeError, match="no usage report"):
        usage.parse_stream("")


@pytest.mark.parametrize(("text", "reason"), [("{oops\n", "is not JSON"), ("[1, 2]\n", "is not an object")])
def test_a_malformed_line_fails_loudly(text, reason):
    with pytest.raises(usage.ShapeError, match=reason):
        usage.parse_stream(text + stream(report([limit("weekly_all", 10)])))


def test_an_error_result_fails_with_its_text():
    with pytest.raises(RuntimeError, match="/usage ended with an error"):
        usage.parse_stream(stream(report([limit("weekly_all", 10)]), is_error=True))


# ------------------------------------------------------------------------- the report


def test_every_known_row_is_kept_in_the_servers_order():
    record = record_of(
        [
            limit("session", 53),
            limit("weekly_all", 28),
            limit("weekly_scoped", 4, scope=model_scope("Model A")),
            limit("weekly_scoped", 7, scope={"model": None, "surface": {"display_name": "Surface B"}}),
        ]
    )
    assert [row["kind"] for row in record["rows"]] == ["session", "weekly_all", "weekly_scoped", "weekly_scoped"]
    assert record["five_hour"] == {"used_percentage": 53.0, "resets_at": RESET}
    assert record["seven_day"] == {"used_percentage": 28.0, "resets_at": RESET}
    assert [(row["scope"], row["name"]) for row in usage.scoped_rows(record)] == [
        ("model", "Model A"),
        ("surface", "Surface B"),
    ]
    assert record["no_five_hour"] is False and record["extra_usage"] is None
    assert record["source"] == "cli" and record["written_at"] == int(NOW)


def test_a_plan_without_a_session_row_has_no_five_hour_window():
    record = record_of([limit("weekly_all", 28)])
    assert record["five_hour"] is None and record["no_five_hour"] is True


def test_a_null_reset_time_is_kept_as_none():
    assert record_of([limit("weekly_all", 0, resets_at=None)])["seven_day"]["resets_at"] is None


def test_a_null_rate_limits_says_the_usage_could_not_be_read():
    with pytest.raises(RuntimeError, match=r"rate_limits is null"):
        usage.record_from_report({"session": {}, "rate_limits": None}, NOW)


def test_null_limits_says_there_are_no_rows():
    with pytest.raises(RuntimeError, match=r"limits is null"):
        usage.record_from_report({"rate_limits": {"limits": None}}, NOW)


def test_no_row_at_all_fails():
    with pytest.raises(RuntimeError, match="no usage row"):
        record_of([])


def test_an_unknown_kind_is_left_out_and_named():
    record = record_of([limit("weekly_all", 28), limit("monthly_all", 90), limit("monthly_all", 91)])
    assert [row["kind"] for row in record["rows"]] == ["weekly_all"]
    assert record["ignored_kinds"] == ["monthly_all"]


def test_only_unknown_kinds_fail():
    with pytest.raises(RuntimeError, match="no usage row this version knows"):
        record_of([limit("monthly_all", 90)])


@pytest.mark.parametrize(
    ("report_value", "reason"),
    [
        (None, "no rate_limits"),
        ([], "no rate_limits"),
        ({"session": {}}, "no rate_limits"),
        ({"rate_limits": []}, "not the documented shape"),
        ({"rate_limits": {}}, "not the documented shape"),
        ({"rate_limits": {"limits": {}}}, "not a list"),
        ({"rate_limits": {"limits": ["row"]}}, "usage row is not the documented shape"),
        ({"rate_limits": {"limits": [{"percent": 3}]}}, "usage row is not the documented shape"),
        ({"rate_limits": {"limits": [{"kind": 3, "percent": 3}]}}, "usage row is not the documented shape"),
    ],
)
def test_a_malformed_report_fails_loudly(report_value, reason):
    with pytest.raises(usage.ShapeError, match=reason):
        usage.record_from_report(report_value, NOW)


@pytest.mark.parametrize("percent", ["28", None, True, -1, float("nan"), float("inf"), [28]])
def test_a_bad_percent_fails_rather_than_shows_a_wrong_number(percent):
    with pytest.raises(usage.ShapeError, match="percent"):
        record_of([limit("weekly_all", percent)])


@pytest.mark.parametrize("resets_at", ["tomorrow", 1700000000, "2030-01-18T14:00:00", ["2030"], ""])
def test_a_bad_reset_time_fails(resets_at):
    with pytest.raises(usage.ShapeError, match="resets_at"):
        record_of([limit("weekly_all", 28, resets_at=resets_at)])


def test_a_z_suffixed_reset_time_is_read():
    assert record_of([limit("weekly_all", 1, resets_at="2030-01-18T14:00:00Z")])["seven_day"]["resets_at"] == RESET


@pytest.mark.parametrize(
    "scope",
    [None, {}, {"model": None, "surface": None}, {"model": {"display_name": ""}}, {"model": {"display_name": 3}}],
)
def test_a_scoped_row_without_a_name_fails(scope):
    with pytest.raises(usage.ShapeError, match="names no model or surface"):
        record_of([limit("weekly_all", 28), limit("weekly_scoped", 3, scope=scope)])


def test_two_session_rows_fail():
    with pytest.raises(usage.ShapeError, match="two session rows"):
        record_of([limit("session", 1), limit("session", 2)])


# ------------------------------------------------------------------------ extra usage


def extra(**values):
    found = {"is_enabled": True, "monthly_limit": 5000, "used_credits": 1234, "utilization": 24, "currency": "USD"}
    return {**found, **values}


def test_extra_usage_is_kept_only_when_enabled():
    assert record_of([limit("weekly_all", 1)], extra(is_enabled=False))["extra_usage"] is None
    kept = record_of([limit("weekly_all", 1)], extra())["extra_usage"]
    assert kept == {"used_credits": 1234, "monthly_limit": 5000, "currency": "USD"}


def test_a_report_without_extra_usage_has_none():
    found = usage.record_from_report({"rate_limits": {"limits": [limit("weekly_all", 1)]}}, NOW)
    assert found["extra_usage"] is None


@pytest.mark.parametrize(
    "value",
    [
        [],
        {"is_enabled": "yes"},
        extra(used_credits="12"),
        extra(monthly_limit=-1),
        extra(currency=3),
        extra(used_credits=True),
    ],
)
def test_malformed_extra_usage_fails(value):
    with pytest.raises(usage.ShapeError, match="extra_usage"):
        record_of([limit("weekly_all", 1)], value)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (extra(), "12.34 / 50.00 USD"),
        (extra(monthly_limit=None), "12.34 USD (no cap of its own)"),
        (extra(currency="JPY", used_credits=1234, monthly_limit=None), "1234 JPY (no cap of its own)"),
        (extra(currency="XTS"), "unknown"),
        (extra(currency=None), "unknown"),
        (extra(used_credits=None), "unknown"),
    ],
)
def test_extra_usage_amounts_are_said_in_their_currency_or_not_at_all(value, text):
    kept = record_of([limit("weekly_all", 1)], value)["extra_usage"]
    assert usage.extra_text(kept, "unknown", "no cap of its own") == text


def test_extra_usage_amounts_follow_the_decimal_mark():
    assert usage.extra_text(extra(), "?", "-", ",") == "12,34 / 50,00 USD"


# ------------------------------------------------------------------------ description


def clock(stamp):
    return datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M") + " (local time)"


def test_the_plain_description_names_every_row_and_the_source():
    record = record_of(
        [limit("session", 53), limit("weekly_all", 28), limit("weekly_scoped", 4, scope=model_scope("Model A"))],
        extra(),
    )
    assert usage.describe(record, NOW + 12, "cached") == [
        f"five-hour: 53%, resets {clock(RESET)}",
        f"seven-day: 28%, resets {clock(RESET)}",
        f"seven-day (Model A): 4%, resets {clock(RESET)}",
        "extra usage: 12.34 / 50.00 USD",
        "reading: cached, 12 s old, from claude /usage",
    ]


def test_the_plain_description_says_what_it_left_out_and_rows_without_reset():
    record = record_of([limit("weekly_all", 0, resets_at=None), limit("monthly_all", 1)])
    lines = usage.describe(record, NOW, "fresh")
    assert "seven-day: 0%, no reset time given" in lines
    assert "ignored: limit kinds this version does not know (monthly_all)" in lines


def test_a_row_past_its_reset_is_unknown():
    record = record_of([limit("weekly_all", 28), limit("weekly_scoped", 4, scope=model_scope("Model A"))])
    lines = usage.describe(record, RESET + 1, "cached")
    assert "seven-day: unknown" in lines and "seven-day (Model A): unknown" in lines


def test_a_record_survives_a_round_trip_through_its_file(tmp_path):
    record = record_of([limit("session", 5), limit("weekly_all", 28)], extra())
    path = tmp_path / "usage.json"
    usage.write_atomic(path, record)
    assert usage.read(path) == json.loads(json.dumps(record))


# ------------------------------------------------------------- breaker: the stream


@pytest.mark.parametrize("separator", [" ", " ", "\x85"])
def test_a_line_separator_inside_a_json_string_does_not_split_the_line(separator):
    # Reproduction: JSON (and Node's JSON.stringify) leaves U+2028, U+2029 and U+0085 raw inside strings, but
    # str.splitlines() breaks a line on them, so a valid stream is refused as "line 2 ... is not JSON".
    text = stream(report([limit("weekly_all", 10)])).replace('"usage"', f'"us{separator}age"', 1)
    found = usage.parse_stream(text)
    assert found["report"]["rate_limits"]["limits"][0]["percent"] == 10


def test_a_stream_with_two_usage_reports_fails_rather_than_keeping_the_last():
    # Reproduction: two assistant lines each carry a usage_report (10% then 90%); parse_stream silently keeps the
    # second, although parsing is meant to be strict and never guess which number is right.
    text = stream(report([limit("weekly_all", 10)]))
    text += json.dumps({"type": "assistant", "usage_report": report([limit("weekly_all", 90)])}) + "\n"
    with pytest.raises(usage.ShapeError):
        usage.parse_stream(text)


@pytest.mark.parametrize("separator", [" ", " ", "\x85"])
def test_a_line_separator_inside_the_init_line_does_not_split_the_stream(separator):
    # Repro: the CLI writes one JSON object per "\n"-terminated line, and JSON.stringify leaves U+2028, U+2029 and
    # U+0085 unescaped inside strings (a folder, plugin or tool name in the init line). str.splitlines() also breaks
    # on them, so a valid stream fails as "line 1 of the /usage stream is not JSON".
    init = json.dumps({"type": "system", "subtype": "init", "cwd": f"a{separator}b"}, ensure_ascii=False)
    text = init + "\n" + stream(report([limit("weekly_all", 10)]))
    assert usage.parse_stream(text)["report"]["rate_limits"]["limits"][0]["percent"] == 10


# ------------------------------------------------------------- reset times Python 3.10 cannot read as they come


@pytest.mark.parametrize(
    "text",
    [
        "2030-01-18T14:00:00Z",
        "2030-01-18T14:00:00.1Z",
        "2030-01-18T14:00:00.1234567+00:00",
        "2030-01-18T15:00:00+0100",
        "2030-01-18T15:00:00+01",
        "2030-01-18 14:00:00,5z",
        "2030-01-18T14:00Z",
    ],
)
def test_reset_times_are_rewritten_in_the_form_every_python_reads(text):
    # Python 3.10's fromisoformat() reads neither 1 or 7 fraction digits, nor "Z", nor an offset without a colon.
    assert usage.epoch(text) == RESET


@pytest.mark.parametrize("text", ["2030-01-18", "2030-01-18T14:00:00", "２０３０-01-18T14:00:00Z", "2030-13-18T14:00Z"])
def test_a_reset_time_that_is_no_iso_time_with_a_zone_is_refused(text):
    with pytest.raises(usage.ShapeError):
        usage.epoch(text)


def test_a_row_out_of_range_is_shown_unknown_with_its_reason_and_the_others_kept():
    found = usage.record_from_report(
        report([limit("session", 5), limit("weekly_all", 1e308), limit("weekly_scoped", 3, scope=model_scope("M"))]),
        NOW,
    )
    assert found["five_hour"]["used_percentage"] == 5.0
    assert found["seven_day"] == {"used_percentage": None, "resets_at": None}
    assert found["rejected"] == ["weekly_all: percent out of range"]
    assert any("shown as unknown: weekly_all: percent out of range" in line for line in usage.describe(found, NOW, "x"))


def test_a_fraction_without_seconds_is_not_read_as_a_fraction_of_a_second():
    # Repro: "14:00.5Z" is 14:00 and half a minute in ISO 8601 (a fraction of the last unit given). ISO_TIME takes
    # the fraction after the minutes, the rewrite gives "14:00.500000+00:00", which Python 3.11 and later read as
    # 14:00:00.5 and Python 3.10 refuses: one input, two answers by version, and the newer one 30 s off.
    value = "2030-01-18T14:00.5Z"
    try:
        found = usage.epoch(value)
    except usage.ShapeError:
        return
    assert found == int(datetime.fromisoformat("2030-01-18T14:00:30+00:00").timestamp())


@pytest.mark.parametrize("value", ["2030-01-18T14:00.5Z", "2030-01-18T14,5Z", "2030-01-18T14.5+01:00"])
def test_a_fraction_of_a_minute_or_an_hour_is_refused_on_every_python(value):
    with pytest.raises(usage.ShapeError):
        usage.epoch(value)


def test_an_unknown_kind_that_cleans_to_nothing_is_named_by_its_escaped_form():
    found = usage.record_from_report(report([limit("weekly_all", 10), limit("​‍", 5)]), NOW)
    assert found["ignored_kinds"] == ["'\\u200b\\u200d'"]
