"""EXDATE and RDATE dates written without VALUE=DATE, as some clients do."""

import datetime

import pytest

import vobject


def event(*lines):
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//test//EN",
            "BEGIN:VEVENT",
            "UID:1",
            "DTSTAMP:20260101T000000Z",
            "DTSTART;VALUE=DATE:20260201",
            *lines,
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )


@pytest.mark.parametrize("name", ["EXDATE", "RDATE"])
@pytest.mark.parametrize("parameter", ["", ";VALUE=DATE-TIME"])
def test_dates_without_value_date(name, parameter):
    cal = vobject.readOne(event(f"{name}{parameter}:20260202, 20260204"))
    line = cal.vevent.contents[name.lower()][0]
    assert line.value == [datetime.date(2026, 2, 2), datetime.date(2026, 2, 4)]
    assert f"\r\n{name};VALUE=DATE:20260202,20260204\r\n" in cal.serialize()


def test_exdate_without_value_date_excludes_the_day():
    cal = vobject.readOne(event("RRULE:FREQ=DAILY;COUNT=3", "EXDATE:20260202"))
    assert list(cal.vevent.rruleset) == [datetime.datetime(2026, 2, 1), datetime.datetime(2026, 2, 3)]


@pytest.mark.parametrize("value", ["2026020", "20260202,20260203T100000", "20261302"])
def test_other_invalid_values_are_still_rejected(value):
    with pytest.raises(vobject.base.ParseError):
        vobject.readOne(event(f"EXDATE:{value}"))


def test_validation_still_rejects_it():
    with pytest.raises(vobject.base.ValidationError):
        vobject.readOne(event("EXDATE:20260202"), validate=True)
