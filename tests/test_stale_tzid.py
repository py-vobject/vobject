"""A TZID read from a file isn't written on a value it no longer applies to (RFC 5545 3.2.19)."""

import datetime
from zoneinfo import ZoneInfo

import pytest

import vobject

UTC = datetime.timezone.utc


def calendar(*lines, component="VEVENT"):
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//test//EN",
            f"BEGIN:{component}",
            "UID:1",
            "DTSTAMP:20260101T000000Z",
            *lines,
            f"END:{component}",
            "END:VCALENDAR",
            "",
        ]
    )


def written(cal, *names):
    """The lines of these properties in the first component that isn't a VTIMEZONE."""
    text = cal.serialize().replace("\r\n ", "")
    component = text[text.index("\r\nUID:1") :]
    return [line for line in component.split("\r\n") if line.startswith(names)]


@pytest.mark.parametrize("tzid", ["UTC", "Etc/UTC"])
def test_utc_tzid_round_trip(tzid):
    cal = vobject.readOne(
        calendar(f"DTSTART;TZID={tzid}:20260201T100000", f"EXDATE;TZID={tzid}:20260202T100000,20260203T100000")
    )
    assert written(cal, "DTSTART", "EXDATE") == ["DTSTART:20260201T100000Z", "EXDATE:20260202T100000Z,20260203T100000Z"]


def test_value_changed_to_utc():
    cal = vobject.readOne(
        calendar(
            "DTSTART;TZID=Europe/Berlin:20260201T100000",
            "EXDATE;TZID=Europe/Berlin:20260202T100000",
            "RDATE;TZID=Europe/Berlin;VALUE=PERIOD:20260203T100000/PT1H,20260204T100000/20260204T110000",
        )
    )
    event = cal.vevent
    event.dtstart.value = event.dtstart.value.astimezone(UTC)
    event.exdate.value = [dt.astimezone(UTC) for dt in event.exdate.value]
    event.rdate.value = [
        (start.astimezone(UTC), end if isinstance(end, datetime.timedelta) else end.astimezone(UTC))
        for start, end in event.rdate.value
    ]
    assert written(cal, "DTSTART", "EXDATE", "RDATE") == [
        "DTSTART:20260201T090000Z",
        "EXDATE:20260202T090000Z",
        "RDATE;VALUE=PERIOD:20260203T090000Z/PT1H,20260204T090000Z/20260204T100000Z",
    ]


def test_value_changed_to_date():
    cal = vobject.readOne(
        calendar("DTSTART;TZID=Europe/Berlin:20260201T100000", "EXDATE;TZID=Europe/Berlin:20260202T100000")
    )
    cal.vevent.dtstart.value = datetime.date(2026, 2, 1)
    cal.vevent.exdate.value = [datetime.date(2026, 2, 2)]
    assert written(cal, "DTSTART", "EXDATE") == ["DTSTART;VALUE=DATE:20260201", "EXDATE;VALUE=DATE:20260202"]


def test_list_changed_to_another_zone_has_its_vtimezone():
    cal = vobject.readOne(calendar("DTSTART:20260201T100000Z", "EXDATE;TZID=Europe/Berlin:20260202T100000"))
    cal.vevent.exdate.value = [datetime.datetime(2026, 2, 2, 10, tzinfo=ZoneInfo("America/New_York"))]
    text = cal.serialize()
    assert "EXDATE;TZID=America/New_York:20260202T100000" in text
    assert "TZID:America/New_York" in text
    assert "Europe/Berlin" not in text


def test_properties_that_must_be_utc():
    cal = vobject.readOne(calendar("CREATED;TZID=Europe/Berlin:20260101T100000"))
    assert written(cal, "CREATED") == ["CREATED:20260101T090000Z"]
    cal = vobject.readOne(calendar("FREEBUSY;TZID=Europe/Berlin:20260101T100000/PT1H", component="VFREEBUSY"))
    assert written(cal, "FREEBUSY") == ["FREEBUSY:20260101T090000Z/PT1H"]


def test_tzid_is_kept_where_it_applies():
    lines = [
        "DTSTART;TZID=Europe/Berlin:20260201T100000",
        "EXDATE;TZID=Europe/Berlin:20260202T100000",
        "RDATE;TZID=Europe/Berlin;VALUE=PERIOD:20260203T100000/PT1H",
    ]
    cal = vobject.readOne(calendar(*lines))
    assert written(cal, "DTSTART", "EXDATE", "RDATE") == lines


def test_unknown_tzid_is_kept():
    lines = ["DTSTART;TZID=Nowhere/Town:20260201T100000", "EXDATE;TZID=Nowhere/Town:20260202T100000"]
    cal = vobject.readOne(calendar(*lines))
    text = cal.serialize(validate=False)
    for line in lines:
        assert line in text
