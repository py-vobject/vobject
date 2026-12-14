import datetime
from zoneinfo import ZoneInfo

import pytest
import pytz
from dateutil import tz

import vobject
from vobject.icalendar import dateTimeToString, tzinfo_eq, utc


class FutureStandardOffset(datetime.tzinfo):
    """A zone with a standard offset change after the old comparison window."""

    def utcoffset(self, dt):
        return datetime.timedelta(hours=1 if dt is not None and dt.year >= 2021 else 0)

    def dst(self, dt):
        return datetime.timedelta(0)

    def tzname(self, dt):
        return "Test Future Standard Offset"


def test_standard_offset_change_after_2020_is_not_utc():
    zone = FutureStandardOffset()
    value = datetime.datetime(2025, 2, 1, 12, tzinfo=zone)
    assert not tzinfo_eq(zone, utc)
    assert tzinfo_eq(zone, utc, 2000, 2020)
    assert dateTimeToString(value) == "20250201T120000"
    assert dateTimeToString(value, convertToUTC=True) == "20250201T110000Z"
    calendar = vobject.iCalendar()
    calendar.add("vevent").add("dtstart").value = value
    wire = calendar.serialize()
    assert "DTSTART;TZID=Test Future Standard Offset:20250201T120000" in wire
    restored = vobject.readOne(wire).vevent.dtstart.value
    assert restored.astimezone(datetime.timezone.utc) == value.astimezone(datetime.timezone.utc)


def test_historical_nonzero_offset_is_not_rendered_as_utc():
    local = datetime.datetime(1905, 6, 1, 9, tzinfo=ZoneInfo("Africa/Abidjan"))
    assert dateTimeToString(local) == "19050601T090000"
    assert dateTimeToString(local, convertToUTC=True) == "19050601T091608Z"


@pytest.mark.parametrize("tzid", ["Europe/London", "Africa/Abidjan"])
def test_zero_offset_at_a_single_instant_keeps_tzid(tzid):
    value = datetime.datetime(2025, 1, 15, 9, tzinfo=ZoneInfo(tzid))
    calendar = vobject.iCalendar()
    calendar.add("vevent").add("dtstart").value = value

    assert f"DTSTART;TZID={tzid}:20250115T090000" in calendar.serialize().splitlines()
    assert dateTimeToString(value, convertToUTC=True) == "20250115T090000Z"


def test_fixed_utc_representations_keep_z_suffix():
    for zone in (datetime.timezone.utc, tz.tzutc(), tz.tzoffset("zero", 0), pytz.UTC, ZoneInfo("UTC")):
        value = datetime.datetime(2025, 2, 1, 12, tzinfo=zone)
        assert dateTimeToString(value) == "20250201T120000Z"
