"""
Values that NorfairKing/ical's interoperability tests found we changed or refused.

See https://github.com/NorfairKing/ical/issues/61.
"""

import datetime

import pytest

import vobject

TEST_ZONE = """BEGIN:VTIMEZONE
TZID:Test
BEGIN:STANDARD
DTSTART:19671029T020000
TZOFFSETFROM:-0400
TZOFFSETTO:-0500
END:STANDARD
END:VTIMEZONE
"""


def calendar(*lines, component="VEVENT", timezone=""):
    body = "\n".join(("UID:0", "DTSTAMP:19960704T120000Z") + lines)
    text = (
        f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\n{timezone}BEGIN:{component}\n{body}\nEND:{component}\nEND:VCALENDAR\n"
    )
    return text.replace("\n", "\r\n")


@pytest.mark.parametrize(
    "line",
    [
        "X-A;TZID=Foo:x",
        "SUMMARY;TZID=Foo:x",
        "X-A;TZID=Foo;VALUE=TIME:010203",
        "EXDATE;TZID=Foo:20200101T120000",
        "DTSTART;TZID=Foo:20200101T120000",
    ],
)
def test_unknown_tzid_can_be_written(line):
    output = vobject.readOne(calendar(line)).serialize()
    assert line in output.split("\r\n")
    assert "VTIMEZONE" not in output


def test_tzid_in_another_case_than_its_vtimezone():
    text = calendar("DTSTART;TZID=Test:20200101T120000", "X-A;TZID=TEST;VALUE=TIME:010203", timezone=TEST_ZONE)
    output = vobject.readOne(text).serialize()
    assert "X-A;TZID=TEST;VALUE=TIME:010203\r\n" in output
    assert output.count("BEGIN:VTIMEZONE") == 1


def test_known_tzid_still_gets_a_vtimezone():
    line = "X-A;TZID=Europe/Paris;VALUE=DATE-TIME:20200101T120000"
    output = vobject.readOne(calendar(line)).serialize()
    assert line in output
    assert "TZID:Europe/Paris\r\n" in output


def test_journal_with_several_descriptions():
    output = vobject.readOne(calendar("DESCRIPTION:a", "DESCRIPTION:b", component="VJOURNAL")).serialize()
    assert "DESCRIPTION:a\r\nDESCRIPTION:b\r\n" in output


@pytest.mark.parametrize(
    "line, value",
    [
        ("CATEGORIES:a,", ["a", ""]),
        ("CATEGORIES:,", ["", ""]),
        ("CATEGORIES:a,,b", ["a", "", "b"]),
        ("CATEGORIES:a\\,", ["a,"]),
        ("CATEGORIES:", [""]),
        ("RESOURCES:a,", ["a", ""]),
        ("REQUEST-STATUS:2.0;", ["2.0", ""]),
        ("REQUEST-STATUS:2.0;a;", ["2.0", "a", ""]),
    ],
)
def test_empty_last_value_is_kept(line, value):
    cal = vobject.readOne(calendar(line))
    assert cal.vevent.contents[line.split(":")[0].lower()][0].value == value
    assert line in cal.serialize().split("\r\n")


def _card(version, *lines):
    lines = ("BEGIN:VCARD", f"VERSION:{version}", "FN:x", *lines, "END:VCARD")
    return vobject.readOne("".join(f"{line}\r\n" for line in lines))


@pytest.mark.parametrize("version", ["2.1", "3.0", "4.0"])
@pytest.mark.parametrize(
    "line, value",
    [
        ("ORG:ABC;", ["ABC"]),
        ("ORG:ABC;;", ["ABC"]),
        ("ORG:ABC;;Sales;", ["ABC", "", "Sales"]),
        ("ORG:;Sales", ["", "Sales"]),
        ("ORG:;", [""]),
        ("ORG:", [""]),
    ],
)
def test_empty_units_at_the_end_of_org_are_dropped(version, line, value):
    assert _card(version, "N:x;;;;", line).org.value == value


@pytest.mark.parametrize("version", ["3.0", "4.0"])
def test_empty_values_at_the_end_of_a_name_field_are_dropped(version):
    name = _card(version, "N:Doe,;Jo,,;A,,B,;;").n.value
    assert (name.family, name.given, name.additional, name.prefix) == ("Doe", "Jo", ["A", "", "B"], "")


def test_attendee_of_an_alarm_is_not_escaped():
    attendee = "ATTENDEE:mailto:a,b@example.com"
    alarm = ("BEGIN:VALARM", "ACTION:EMAIL", "TRIGGER:-PT5M", "DESCRIPTION:a", "SUMMARY:a", attendee, "END:VALARM")
    cal = vobject.readOne(calendar(*alarm))
    assert cal.vevent.valarm.attendee.value == "mailto:a,b@example.com"
    assert attendee in cal.serialize().split("\r\n")


def test_year_0_is_read_as_2000():
    """A Google Calendar feed once had an event created in the year 0."""
    created = vobject.readOne(calendar("CREATED:00000101T000000Z")).vevent.created.value
    assert created == datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)
