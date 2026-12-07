"""Leap seconds in iCalendar DATE-TIME values (RFC 5545 3.3.12)."""

import datetime

import dateutil.tz

import vobject

LEAP_SECOND_EVENT = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\nBEGIN:VEVENT\r\nUID:leap\r\n"
    "DTSTAMP:20260101T000000Z\r\n%s\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)


def test_leap_second_datetime_read_as_second_59():
    """
    RFC 5545 3.3.12: implementations without leap seconds SHOULD read second
    60 as 59.  A DTSTART with one used to fail to parse as a DATE-TIME and be
    read as an all-day DATE instead.
    """
    utc = dateutil.tz.tzutc()
    expected = datetime.datetime(2016, 12, 31, 23, 59, 59, tzinfo=utc)
    cal = vobject.readOne(LEAP_SECOND_EVENT % "DTSTART:20161231T235960Z\r\nRDATE:20161231T235960Z,20170101T120000Z")
    assert cal.vevent.dtstart.value == expected
    assert cal.vevent.rdate.value[0] == expected
    assert "DTSTART:20161231T235959Z" in cal.serialize()


def test_leap_second_period_start():
    cal = vobject.readOne(LEAP_SECOND_EVENT % "DTSTART:20161231T120000Z\r\nRDATE;VALUE=PERIOD:20161231T235960Z/PT1H")
    assert cal.vevent.rdate.value[0][0] == datetime.datetime(2016, 12, 31, 23, 59, 59, tzinfo=dateutil.tz.tzutc())


def test_leap_second_string_to_datetime():
    for strict in (False, True):
        assert vobject.icalendar.stringToDateTime("19970630T235960Z", strict=strict).second == 59
