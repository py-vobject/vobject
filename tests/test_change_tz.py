import datetime
import sys
import zoneinfo

import dateutil
import pytest
import pytz

import vobject
from vobject.cli.tz import change_tz, convert_events, legacy_main


class StubCal:
    class StubEvent:
        class Node:
            def __init__(self, value):
                self.value = value

        def __init__(self, dtstart, dtend):
            self.dtstart = self.Node(dtstart)
            self.dtend = self.Node(dtend)

    def __init__(self, dates):
        """
        dates is a list of tuples (dtstart, dtend)
        """
        self.vevent_list = [self.StubEvent(*d) for d in dates]


def test_change_tz():
    """
    Change the timezones of events in a component to a different
    timezone
    """

    # Setup - create a stub vevent list
    old_tz = dateutil.tz.gettz("UTC")  # 0:00
    new_tz = dateutil.tz.gettz("America/Chicago")  # -5:00

    dates = [
        (
            datetime.datetime(1999, 12, 31, 23, 59, 59, 0, tzinfo=old_tz),
            datetime.datetime(2000, 1, 1, 0, 0, 0, 0, tzinfo=old_tz),
        ),
        (
            datetime.datetime(2010, 12, 31, 23, 59, 59, 0, tzinfo=old_tz),
            datetime.datetime(2011, 1, 2, 3, 0, 0, 0, tzinfo=old_tz),
        ),
    ]

    cal = StubCal(dates)

    # Exercise - change the timezone
    change_tz(cal, new_tz, dateutil.tz.gettz("UTC"))

    # Test - that the tzs were converted correctly
    expected_new_dates = [
        (
            datetime.datetime(1999, 12, 31, 17, 59, 59, 0, tzinfo=new_tz),
            datetime.datetime(1999, 12, 31, 18, 0, 0, 0, tzinfo=new_tz),
        ),
        (
            datetime.datetime(2010, 12, 31, 17, 59, 59, 0, tzinfo=new_tz),
            datetime.datetime(2011, 1, 1, 21, 0, 0, 0, tzinfo=new_tz),
        ),
    ]

    for vevent, expected_datepair in zip(cal.vevent_list, expected_new_dates):
        assert vevent.dtstart.value == expected_datepair[0]
        assert vevent.dtend.value == expected_datepair[1]


def test_change_tz_utc_only():
    """
    Change any UTC timezones of events in a component to a different
    timezone
    """

    # Setup - create a stub vevent list
    utc_tz = dateutil.tz.gettz("UTC")  # 0:00
    non_utc_tz = dateutil.tz.gettz("America/Santiago")  # -4:00
    new_tz = dateutil.tz.gettz("America/Chicago")  # -5:00

    dates = [
        (
            datetime.datetime(1999, 12, 31, 23, 59, 59, 0, tzinfo=utc_tz),
            datetime.datetime(2000, 1, 1, 0, 0, 0, 0, tzinfo=non_utc_tz),
        )
    ]

    cal = StubCal(dates)

    # Exercise - change the timezone passing utc_only=True
    change_tz(cal, new_tz, dateutil.tz.gettz("UTC"), utc_only=True)

    # Test - that only the utc item has changed
    expected_new_dates = [(datetime.datetime(1999, 12, 31, 17, 59, 59, 0, tzinfo=new_tz), dates[0][1])]

    for vevent, expected_datepair in zip(cal.vevent_list, expected_new_dates):
        assert vevent.dtstart.value == expected_datepair[0]
        assert vevent.dtend.value == expected_datepair[1]


def test_change_tz_default():
    """
    Change the timezones of events in a component to a different
    timezone, passing a default timezone that is assumed when the events
    don't have one
    """

    # Setup - create a stub vevent list
    new_tz = dateutil.tz.gettz("America/Chicago")  # -5:00

    dates = [
        (
            datetime.datetime(1999, 12, 31, 23, 59, 59, 0, tzinfo=None),
            datetime.datetime(2000, 1, 1, 0, 0, 0, 0, tzinfo=None),
        )
    ]

    cal = StubCal(dates)

    # Exercise - change the timezone
    change_tz(cal, new_tz, dateutil.tz.gettz("UTC"))

    # Test - that the tzs were converted correctly
    expected_new_dates = [
        (
            datetime.datetime(1999, 12, 31, 17, 59, 59, 0, tzinfo=new_tz),
            datetime.datetime(1999, 12, 31, 18, 0, 0, 0, tzinfo=new_tz),
        )
    ]

    for vevent, expected_datepair in zip(cal.vevent_list, expected_new_dates):
        assert vevent.dtstart.value == expected_datepair[0]
        assert vevent.dtend.value == expected_datepair[1]


def _calendar(dtstart):
    return vobject.readOne(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\nBEGIN:VEVENT\r\nUID:1\r\n"
        f"DTSTAMP:20260101T000000Z\r\n{dtstart}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )


@pytest.mark.parametrize(
    "utc",
    [datetime.timezone.utc, dateutil.tz.tzutc(), pytz.utc, zoneinfo.ZoneInfo("UTC"), zoneinfo.ZoneInfo("Etc/UTC")],
    ids=repr,
)
def test_change_tz_utc_only_any_utc_tzinfo(utc):
    """utc_only converts every datetime that would be written with a Z, whatever its UTC tzinfo."""
    new_tz = dateutil.tz.gettz("America/Chicago")
    dtstart = datetime.datetime(2026, 6, 1, 12, 0, tzinfo=utc)
    dtend = datetime.datetime(2026, 6, 1, 13, 0, tzinfo=dateutil.tz.gettz("America/Santiago"))
    cal = StubCal([(dtstart, dtend)])

    change_tz(cal, new_tz, dateutil.tz.gettz("UTC"), utc_only=True)

    event = cal.vevent_list[0]
    # Aware datetimes compare equal across zones, so check the zone as well.
    assert event.dtstart.value == dtstart
    assert event.dtstart.value.tzinfo is new_tz
    assert event.dtend.value.tzinfo is dtend.tzinfo


def test_change_tz_utc_only_reads_tzid_utc():
    """An event read with TZID=Etc/UTC is a UTC event for utc_only."""
    new_tz = zoneinfo.ZoneInfo("Europe/Berlin")
    cal = _calendar("DTSTART;TZID=Etc/UTC:20260601T120000")

    change_tz(cal, new_tz, dateutil.tz.gettz("UTC"), utc_only=True)

    assert cal.vevent.dtstart.value.tzinfo is new_tz
    assert "DTSTART;TZID=Europe/Berlin:20260601T140000" in cal.serialize()


def test_convert_events_unknown_timezone(tmp_path):
    """A misspelled timezone is an error, not a conversion to the computer's local time."""
    ics_file = tmp_path / "events.ics"
    ics_file.write_text(_calendar("DTSTART:20260601T120000Z").serialize(), encoding="utf-8")

    with pytest.raises(ValueError, match="Europe/Berln"):
        convert_events(False, str(ics_file), "Europe/Berln")
    assert not (tmp_path / "events.ics.converted").exists()


def test_legacy_main_unknown_timezone(tmp_path, monkeypatch):
    ics_file = tmp_path / "events.ics"
    ics_file.write_text(_calendar("DTSTART:20260601T120000Z").serialize(), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["change_tz", str(ics_file), "Europe/Berln"])

    with pytest.raises(SystemExit, match="unknown timezone: Europe/Berln"):
        legacy_main()
    assert not (tmp_path / "events.ics.converted").exists()
