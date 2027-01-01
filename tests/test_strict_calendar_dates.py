import datetime

import pytest

import vobject
from vobject.base import ParseError, ValidationError
from vobject.icalendar import stringToDateTime


def _calendar_with(property_line):
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:example\r\nDTSTAMP:20260101T000000Z\r\n"
        f"{property_line}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )


@pytest.mark.parametrize(
    "value", ["20260101X123456", "20260101T123456Zmore", "20260101T123456+0100", "00000101T123456"]
)
def test_strict_datetime_rejects_values_permissive_mode_accepts(value):
    with pytest.raises(ParseError, match="DATE-TIME"):
        stringToDateTime(value, strict=True)
    assert isinstance(stringToDateTime(value), datetime.datetime)

    source = _calendar_with(f"DTSTART:{value}")
    with pytest.raises(ValidationError, match="DTSTART"):
        vobject.readOne(source, validate=True, transform=False)
    assert isinstance(vobject.readOne(source).vevent.dtstart.value, datetime.datetime)


@pytest.mark.parametrize(
    "property_line",
    [
        "DTSTART;VALUE=DATE:20260101tail",
        "DTSTART;VALUE=DATE:20260229",
        "DTSTART;VALUE=DATE:00000101",
        "DTSTART:20260101",
        "DTSTART:20260101T246000",
        "RDATE:20260101T123456Z,20260102X123456Z",
    ],
)
def test_strict_calendar_rejects_invalid_date_values(property_line):
    with pytest.raises(ValidationError):
        vobject.readOne(_calendar_with(property_line), validate=True, transform=False)


def test_strict_dates_accept_leap_day_and_leap_second():
    event = vobject.readOne(_calendar_with("DTSTART;VALUE=DATE:20240229"), validate=True).vevent
    assert event.dtstart.value == datetime.date(2024, 2, 29)
    assert stringToDateTime("20161231T235960Z", strict=True).second == 59
