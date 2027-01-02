"""VTIMEZONEs generated for time zones that don't know about DST, such as datetime.timezone."""

import datetime

import pytest
from dateutil import tz

import vobject
from vobject.icalendar import getTransition, includes_dst_offset, omits_dst_offset

INDIA = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def test_fixed_offset_is_standard_time():
    cal = vobject.iCalendar()
    cal.add("vevent").add("dtstart").value = datetime.datetime(2026, 1, 1, 10, tzinfo=INDIA)
    text = cal.serialize()
    assert "BEGIN:STANDARD" in text
    assert "BEGIN:DAYLIGHT" not in text
    assert "TZOFFSETTO:+0530" in text


def test_fixed_offset_reads_back_without_dst():
    cal = vobject.iCalendar()
    cal.add("vevent").add("dtstart").value = datetime.datetime(2026, 1, 1, 10, tzinfo=INDIA)
    value = vobject.readOne(cal.serialize()).vevent.dtstart.value
    assert value.utcoffset() == datetime.timedelta(hours=5, minutes=30)
    assert value.dst() == datetime.timedelta(0)


@pytest.mark.parametrize("name", ["daylight", "standard"])
def test_zones_with_unknown_and_zero_dst_have_the_same_transitions(name):
    zero = tz.tzoffset("X", 3600)
    unknown = datetime.timezone(datetime.timedelta(hours=1))
    assert getTransition(name, 2026, unknown) == getTransition(name, 2026, zero)


def test_unknown_dst_is_no_dst():
    dt = datetime.datetime(2026, 7, 1)
    assert not includes_dst_offset(INDIA, dt)
    assert omits_dst_offset(INDIA, dt)


@pytest.mark.parametrize("minutes", [330, -480])
def test_unnamed_offset_is_not_written_as_floating(minutes):
    # dateutil's parsers return tz.tzoffset(None, ...), which has no tzname
    start = datetime.datetime(2026, 1, 1, 10, tzinfo=tz.tzoffset(None, minutes * 60))
    cal = vobject.iCalendar()
    cal.add("vevent").add("dtstart").value = start
    value = vobject.readOne(cal.serialize()).vevent.dtstart.value
    assert value.utcoffset() == datetime.timedelta(minutes=minutes)
    assert value == start
