"""Time zones: VTIMEZONE creation and serialization, and the DST helpers (from test_icalendar.py)."""

import datetime
import io
import zoneinfo

import dateutil
import pytest

import vobject

timezones = (
    "BEGIN:VTIMEZONE\r\n"
    "TZID:US/Pacific\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:19671029T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10\r\n"
    "TZOFFSETFROM:-0700\r\n"
    "TZOFFSETTO:-0800\r\n"
    "TZNAME:PST\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:19870405T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=4\r\n"
    "TZOFFSETFROM:-0800\r\n"
    "TZOFFSETTO:-0700\r\n"
    "TZNAME:PDT\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
    "\r\n"
    "BEGIN:VTIMEZONE\r\n"
    "TZID:US/Eastern\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:19671029T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10\r\n"
    "TZOFFSETFROM:-0400\r\n"
    "TZOFFSETTO:-0500\r\n"
    "TZNAME:EST\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:19870405T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=4\r\n"
    "TZOFFSETFROM:-0500\r\n"
    "TZOFFSETTO:-0400\r\n"
    "TZNAME:EDT\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
    "\r\n"
    "BEGIN:VTIMEZONE\r\n"
    "TZID:Santiago\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:19700314T000000\r\n"
    "TZOFFSETFROM:-0300\r\n"
    "TZOFFSETTO:-0400\r\n"
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SA\r\n"
    "TZNAME:Pacific SA Standard Time\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:19701010T000000\r\n"
    "TZOFFSETFROM:-0400\r\n"
    "TZOFFSETTO:-0300\r\n"
    "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=2SA\r\n"
    "TZNAME:Pacific SA Daylight Time\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
    "\r\n"
    "BEGIN:VTIMEZONE\r\n"
    "TZID:W. Europe\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:19701025T030000\r\n"
    "TZOFFSETFROM:+0200\r\n"
    "TZOFFSETTO:+0100\r\n"
    "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU\r\n"
    "TZNAME:W. Europe Standard Time\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:19700329T020000\r\n"
    "TZOFFSETFROM:+0100\r\n"
    "TZOFFSETTO:+0200\r\n"
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU\r\n"
    "TZNAME:W. Europe Daylight Time\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
    "\r\n"
    "BEGIN:VTIMEZONE\r\n"
    "TZID:US/Fictitious-Eastern\r\n"
    "LAST-MODIFIED:19870101T000000Z\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:19671029T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10\r\n"
    "TZOFFSETFROM:-0400\r\n"
    "TZOFFSETTO:-0500\r\n"
    "TZNAME:EST\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:19870405T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=4;UNTIL=20050403T070000Z\r\n"
    "TZOFFSETFROM:-0500\r\n"
    "TZOFFSETTO:-0400\r\n"
    "TZNAME:EDT\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
    "\r\n"
    "BEGIN:VTIMEZONE\r\n"
    "TZID:America/Montreal\r\n"
    "LAST-MODIFIED:20051013T233643Z\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:20050403T070000\r\n"
    "TZOFFSETTO:-0400\r\n"
    "TZOFFSETFROM:+0000\r\n"
    "TZNAME:EDT\r\n"
    "END:DAYLIGHT\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:20051030T020000\r\n"
    "TZOFFSETTO:-0500\r\n"
    "TZOFFSETFROM:-0400\r\n"
    "TZNAME:EST\r\n"
    "END:STANDARD\r\n"
    "END:VTIMEZONE\r\n"
)

us_eastern = (
    "BEGIN:VTIMEZONE\r\n"
    "TZID:US/Eastern\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:20001029T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10;UNTIL=20061029T060000Z\r\n"
    "TZNAME:EST\r\n"
    "TZOFFSETFROM:-0400\r\n"
    "TZOFFSETTO:-0500\r\n"
    "END:STANDARD\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:20071104T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=11\r\n"
    "TZNAME:EST\r\n"
    "TZOFFSETFROM:-0400\r\n"
    "TZOFFSETTO:-0500\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:20000402T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=4;UNTIL=20060402T070000Z\r\n"
    "TZNAME:EDT\r\n"
    "TZOFFSETFROM:-0500\r\n"
    "TZOFFSETTO:-0400\r\n"
    "END:DAYLIGHT\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:20070311T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=2SU;BYMONTH=3\r\n"
    "TZNAME:EDT\r\n"
    "TZOFFSETFROM:-0500\r\n"
    "TZOFFSETTO:-0400\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
)


def test_delta_to_offset():
    """Test deltaToOffset() function."""

    # Sydney
    delta = datetime.timedelta(hours=10)
    assert vobject.icalendar.deltaToOffset(delta) == "+1000"

    # New York
    delta = datetime.timedelta(hours=-5)
    assert vobject.icalendar.deltaToOffset(delta), "-0500"

    # Adelaide (see https://github.com/py-vobject/vobject/pull/12)
    delta = datetime.timedelta(hours=9, minutes=30)
    assert vobject.icalendar.deltaToOffset(delta), "+0930"


def test_vtimezone_creation():
    """
    Test timezones
    """
    tzs = dateutil.tz.tzical(io.StringIO(timezones))
    pacific = vobject.icalendar.TimezoneComponent(tzs.get("US/Pacific"))
    assert str(pacific) == "<VTIMEZONE | <TZID{}[]US/Pacific>>"

    santiago = vobject.icalendar.TimezoneComponent(tzs.get("Santiago"))
    assert str(santiago) == "<VTIMEZONE | <TZID{}[]Santiago>>"

    for year in range(2001, 2010):
        for month in (2, 9):
            dt = datetime.datetime(year, month, 15, tzinfo=tzs.get("Santiago"))
            assert dt.replace(tzinfo=tzs.get("Santiago")) == dt


def test_timezone_serializing():
    """
    Serializing with timezones test
    """
    tzs = dateutil.tz.tzical(io.StringIO(timezones))
    pacific = tzs.get("US/Pacific")
    cal = vobject.base.Component("VCALENDAR")
    cal.setBehavior(vobject.icalendar.VCalendar2_0)
    ev = cal.add("vevent")
    ev.add("dtstart").value = datetime.datetime(2005, 10, 12, 9, tzinfo=pacific)

    evruleset = dateutil.rrule.rruleset()
    evruleset.rrule(
        dateutil.rrule.rrule(
            dateutil.rrule.WEEKLY, interval=2, byweekday=[2, 4], until=datetime.datetime(2005, 12, 15, 9)
        )
    )
    evruleset.rrule(dateutil.rrule.rrule(dateutil.rrule.MONTHLY, bymonthday=[-1, -5]))
    evruleset.exdate(datetime.datetime(2005, 10, 14, 9, tzinfo=pacific))
    ev.rruleset = evruleset
    ev.add("duration").value = datetime.timedelta(hours=1)

    apple = tzs.get("America/Montreal")
    ev.dtstart.value = datetime.datetime(2005, 10, 12, 9, tzinfo=apple)


def test_pytz_timezone_serializing(monkeypatch):
    """
    Serializing with timezones from pytz test
    """
    try:
        import pytz
    except ImportError:
        pytest.skip("pytz not installed")

    # Avoid conflicting cached tzinfo from other tests.  Unregister on a copy
    # of the TZID registry, so later tests still find "UTC" as tzutc().
    monkeypatch.setattr(vobject.icalendar, "__tzidMap", dict(vobject.icalendar.__tzidMap))

    def unregister_tzid(tzid):
        """Clear tzid from icalendar TZID registry"""
        if vobject.icalendar.getTzid(tzid, False):
            vobject.icalendar.registerTzid(tzid, None)

    unregister_tzid("US/Eastern")
    eastern = pytz.timezone("US/Eastern")
    cal = vobject.base.Component("VCALENDAR")
    cal.setBehavior(vobject.icalendar.VCalendar2_0)
    ev = cal.add("vevent")
    ev.add("dtstart").value = eastern.localize(datetime.datetime(2008, 10, 12, 9))
    serialized = cal.serialize()

    assert us_eastern.replace("\r\n", "\n") in serialized.replace("\r\n", "\n")

    # Exhaustively test all zones (just looking for no errors)
    for tzname in pytz.all_timezones:
        unregister_tzid(tzname)
        tz = vobject.icalendar.TimezoneComponent(tzinfo=pytz.timezone(tzname))
        tz.serialize()


# A VTIMEZONE holding only a TZID, as written by OneCalendar
# (PRODID:-//Codespark//OneCalendar//EN).  RFC 5545 requires a STANDARD or
# DAYLIGHT observance, but such calendars should still be readable.
VTIMEZONE_WITHOUT_OBSERVANCES = (
    "BEGIN:VCALENDAR\r\n"
    "VERSION:2.0\r\n"
    "PRODID:-//Codespark//OneCalendar//EN\r\n"
    "BEGIN:VTIMEZONE\r\n"
    "TZID:Europe/Amsterdam\r\n"
    "END:VTIMEZONE\r\n"
    "BEGIN:VEVENT\r\n"
    "SUMMARY:Busy\r\n"
    "CLASS:CONFIDENTIAL\r\n"
    "DTSTART;TZID=Europe/Amsterdam:20261207T130000\r\n"
    "DTEND;TZID=Europe/Amsterdam:20261207T140000\r\n"
    "UID:c068bdf8-a88f-47f0-89bd-afaa3ccf3af1\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)


def test_vtimezone_without_observances():
    """A VTIMEZONE with only a TZID doesn't make the calendar unparseable."""
    cal = vobject.readOne(VTIMEZONE_WITHOUT_OBSERVANCES)
    assert cal.vtimezone.tzinfo is None
    assert cal.vevent.summary.value == "Busy"


def test_vtimezone_without_observances_tzid_lookup():
    """The TZID of a VTIMEZONE without observances is resolved by name."""
    cal = vobject.readOne(VTIMEZONE_WITHOUT_OBSERVANCES)
    utc = dateutil.tz.tzutc()
    assert cal.vevent.dtstart.value.astimezone(utc) == datetime.datetime(2026, 12, 7, 12, 0, tzinfo=utc)
    assert cal.vevent.dtend.value.astimezone(utc) == datetime.datetime(2026, 12, 7, 13, 0, tzinfo=utc)


def test_vtimezone_without_observances_serialize():
    """
    Serializing still fails validation, since RFC 5545 requires an
    observance; validate=False writes the VTIMEZONE back unchanged.
    """
    cal = vobject.readOne(VTIMEZONE_WITHOUT_OBSERVANCES)
    with pytest.raises(vobject.base.ValidationError, match="STANDARD or a DAYLIGHT"):
        cal.serialize()
    assert "BEGIN:VTIMEZONE\r\nTZID:Europe/Amsterdam\r\nEND:VTIMEZONE\r\n" in cal.serialize(validate=False)


def test_vtimezone_without_observances_validate():
    """Parsing with validate=True rejects a VTIMEZONE without observances."""
    with pytest.raises(vobject.base.ValidationError, match="STANDARD or a DAYLIGHT"):
        vobject.readOne(VTIMEZONE_WITHOUT_OBSERVANCES, validate=True)


def test_includes_dst_offset():
    tz = dateutil.tz.gettz("US/Eastern")
    assert tz is not None

    # Simple first
    dt = datetime.datetime(2020, 1, 1)
    assert not vobject.icalendar.includes_dst_offset(tz, dt)
    dt = datetime.datetime(2020, 7, 1)
    assert vobject.icalendar.includes_dst_offset(tz, dt)


def test_omits_dst_offset():

    # Check dateutil, pytz, and zoneinfo (3.9+) tzinfo instances
    _timezones = []
    if "dateutil" in globals():
        tz = dateutil.tz.gettz("America/New_York")
        assert tz is not None
        _timezones.append(tz)

    # zoneinfo
    tz = zoneinfo.ZoneInfo("America/New_York")
    assert tz is not None
    _timezones.append(tz)

    for tz in _timezones:
        dt = datetime.datetime(2020, 1, 1)
        assert vobject.icalendar.omits_dst_offset(tz, dt)

        dt = datetime.datetime(2020, 7, 1)
        assert not vobject.icalendar.omits_dst_offset(tz, dt)

        # Entering DST: 2024-03-10 02:00:00 advances to 03:00
        dt = datetime.datetime(2024, 3, 10, 1, 59, 59)
        assert vobject.icalendar.omits_dst_offset(tz, dt)

        dt = datetime.datetime(2024, 3, 10, 3, 0, 0)
        assert not vobject.icalendar.omits_dst_offset(tz, dt)

        dt = datetime.datetime(2024, 3, 10, 3, 0, 1)
        assert not vobject.icalendar.omits_dst_offset(tz, dt)

        # Leaving DST: 2024-11-03 02:00:00 reverts to 01:00:00
        dt = datetime.datetime(2024, 11, 3, 1, 0, 0)  # fold=0
        assert not vobject.icalendar.omits_dst_offset(tz, dt)

        dt = datetime.datetime(2024, 11, 3, 1, 59, 59)  # fold=0
        assert not vobject.icalendar.omits_dst_offset(tz, dt)

        dt = datetime.datetime(2024, 11, 3, 1, 0, 0, fold=1)
        assert vobject.icalendar.omits_dst_offset(tz, dt)

        dt = datetime.datetime(2024, 11, 3, 2, 0, 0, fold=1)
        assert vobject.icalendar.omits_dst_offset(tz, dt)

        dt = datetime.datetime(2024, 11, 3, 2, 0, 1, fold=0)
        assert vobject.icalendar.omits_dst_offset(tz, dt)


def test_first_transition_all_match():
    dts = [
        datetime.datetime(2000, 1, 1, 0, 0, 0),
        datetime.datetime(2000, 1, 1, 1, 0, 0),
        datetime.datetime(2000, 1, 1, 2, 0, 0),
        datetime.datetime(2000, 1, 1, 3, 0, 0),
    ]

    # All datetimes have seconds value of zero, so match, so expecting 'None'
    result = vobject.icalendar.first_transition(dateutil.tz.tzutc(), dts, lambda tz, dt: dt.second == 0)
    assert result is None


def test_first_transition_none_match():
    dts = [
        datetime.datetime(2000, 1, 1, 0, 0, 1),
        datetime.datetime(2000, 1, 1, 1, 0, 1),
        datetime.datetime(2000, 1, 1, 2, 0, 1),
        datetime.datetime(2000, 1, 1, 3, 0, 1),
    ]

    # No datetimes have seconds value of zero, so none match, so first? or last? match FIXME!
    result = vobject.icalendar.first_transition(dateutil.tz.tzutc(), dts, lambda tz, dt: dt.second == 0)
    assert result == dts[3]


def test_first_transition_last_not_match():
    dts = [
        datetime.datetime(2000, 1, 1, 0, 0, 0),
        datetime.datetime(2000, 1, 1, 1, 0, 0),
        datetime.datetime(2000, 1, 1, 2, 0, 0),
        datetime.datetime(2000, 1, 1, 3, 0, 1),
    ]

    result = vobject.icalendar.first_transition(dateutil.tz.tzutc(), dts, lambda tz, dt: dt.second == 0)
    assert result == dts[3]


def test_first_transition_first_not_match():
    dts = [
        datetime.datetime(2000, 1, 1, 0, 0, 1),
        datetime.datetime(2000, 1, 1, 1, 0, 0),
        datetime.datetime(2000, 1, 1, 2, 0, 0),
        datetime.datetime(2000, 1, 1, 3, 0, 0),
    ]

    result = vobject.icalendar.first_transition(dateutil.tz.tzutc(), dts, lambda tz, dt: dt.second == 0)
    assert result == dts[0]


def test_first_transition_multi_not_match():
    dts = [
        datetime.datetime(2000, 1, 1, 0, 0, 0),
        datetime.datetime(2000, 1, 1, 1, 0, 1),
        datetime.datetime(2000, 1, 1, 2, 0, 0),
        datetime.datetime(2000, 1, 1, 3, 0, 1),
    ]

    result = vobject.icalendar.first_transition(dateutil.tz.tzutc(), dts, lambda tz, dt: dt.second == 0)
    assert result == dts[1]
