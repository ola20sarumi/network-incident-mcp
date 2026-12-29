"""Input checks: good input is cleaned up, bad input gets a helpful error."""

import pytest

from network_incident_mcp.validation import (
    ValidationError,
    validate_identifier,
    validate_limit,
    validate_query,
    validate_severity,
    validate_time_range,
    validate_timestamp,
)

# --- Identifiers ---------------------------------------------------------------


def test_identifier_is_trimmed_and_lowercased():
    assert validate_identifier("  SW-HQ-DIST-01 ", "device_id") == "sw-hq-dist-01"


@pytest.mark.parametrize(
    "bad",
    ["", "   ", "sw hq", "sw_hq", "sw;hq", "a" * 65, "rtr-hq-01'--", "../etc/passwd"],
)
def test_identifier_rejects_bad_characters_and_length(bad):
    with pytest.raises(ValidationError, match="lowercase letters, digits and hyphens"):
        validate_identifier(bad, "device_id")


def test_identifier_rejects_non_strings():
    with pytest.raises(ValidationError, match="must be a string"):
        validate_identifier(42, "device_id")  # type: ignore[arg-type]  # wrong type on purpose


# --- Severity --------------------------------------------------------------------


def test_severity_none_means_no_filter():
    assert validate_severity(None) is None


def test_severity_is_case_insensitive():
    assert validate_severity(" Critical ") == "critical"


def test_severity_error_lists_valid_values():
    with pytest.raises(ValidationError, match="critical, major, minor, warning, info"):
        validate_severity("urgent")


# --- Timestamps ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("2026-03-10T08:00:00Z", "2026-03-10T08:00:00Z"),
        ("2026-03-10T08:00:00+00:00", "2026-03-10T08:00:00Z"),
        ("2026-03-10T10:00:00+02:00", "2026-03-10T08:00:00Z"),  # converted to UTC
        ("2026-03-10T08:00:00", "2026-03-10T08:00:00Z"),  # no timezone: treated as UTC
        ("2026-03-10", "2026-03-10T00:00:00Z"),  # date only: midnight UTC
    ],
)
def test_timestamp_is_normalised_to_utc(given, expected):
    assert validate_timestamp(given, "since") == expected


@pytest.mark.parametrize("bad", ["yesterday", "10/03/2026", "2026-13-01", "", "now"])
def test_timestamp_rejects_non_iso_input(bad):
    with pytest.raises(ValidationError, match="ISO 8601"):
        validate_timestamp(bad, "since")


def test_time_range_rejects_start_after_end():
    with pytest.raises(ValidationError, match="must not be after"):
        validate_time_range("2026-03-10T09:00:00Z", "2026-03-10T08:00:00Z")


def test_time_range_allows_open_ends_and_equal_times():
    validate_time_range(None, "2026-03-10T08:00:00Z")
    validate_time_range("2026-03-10T08:00:00Z", None)
    validate_time_range("2026-03-10T08:00:00Z", "2026-03-10T08:00:00Z")


# --- Limits ------------------------------------------------------------------------


@pytest.mark.parametrize("good", [1, 50, 100])
def test_limit_accepts_values_in_range(good):
    assert validate_limit(good, 100) == good


@pytest.mark.parametrize("bad", [0, -1, 101, 10_000])
def test_limit_rejects_values_out_of_range(bad):
    with pytest.raises(ValidationError, match="from 1 to 100"):
        validate_limit(bad, 100)


@pytest.mark.parametrize("bad", [True, "5", 5.0, None])
def test_limit_rejects_non_integers(bad):
    with pytest.raises(ValidationError, match="whole number"):
        validate_limit(bad, 100)


# --- Search text -------------------------------------------------------------------


def test_query_is_trimmed():
    assert validate_query("  power supply ") == "power supply"


def test_query_none_means_no_text_filter():
    assert validate_query(None) is None


@pytest.mark.parametrize("bad", ["", "   "])
def test_query_rejects_blank_text(bad):
    with pytest.raises(ValidationError, match="must not be empty"):
        validate_query(bad)


def test_query_rejects_very_long_text():
    with pytest.raises(ValidationError, match="at most 200"):
        validate_query("x" * 201)
