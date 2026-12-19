"""BYHOUR, BYMINUTE and BYSECOND when setting a component's rruleset."""

import datetime

import pytest

import vobject


@pytest.mark.parametrize(
    "rule, expected",
    [
        ("FREQ=DAILY;COUNT=4;BYHOUR=9,17", "FREQ=DAILY;COUNT=4;BYHOUR=9,17"),
        ("FREQ=HOURLY;INTERVAL=3;COUNT=3;BYMINUTE=15", "FREQ=HOURLY;INTERVAL=3;COUNT=3;BYMINUTE=15"),
        ("FREQ=MINUTELY;COUNT=3;BYSECOND=0,30", "FREQ=MINUTELY;COUNT=3;BYSECOND=0,30"),
        ("FREQ=WEEKLY;COUNT=4;BYDAY=MO;BYHOUR=8,12;BYMINUTE=30", "FREQ=WEEKLY;COUNT=4;BYHOUR=8,12;BYMINUTE=30"),
    ],
)
def test_set_rruleset_keeps_time_parts(rule, expected):
    """
    BYHOUR, BYMINUTE and BYSECOND used to be dropped, which changed the
    occurrences.
    """
    vevent = vobject.icalendar.RecurringComponent(name="VEVENT")
    vevent.add("dtstart").value = datetime.datetime(2024, 1, 1, 10)
    vevent.add("rrule").value = rule
    rruleset = vevent.rruleset

    vevent.rruleset = rruleset
    assert vevent.rrule.value == expected
    assert list(vevent.rruleset) == list(rruleset)


@pytest.mark.parametrize(
    "rule, expected",
    [
        ("FREQ=DAILY;COUNT=3", "FREQ=DAILY;COUNT=3"),
        ("FREQ=DAILY;COUNT=3;BYHOUR=10;BYMINUTE=0", "FREQ=DAILY;COUNT=3"),
        ("FREQ=HOURLY;COUNT=3", "FREQ=HOURLY;COUNT=3"),
    ],
)
def test_set_rruleset_leaves_out_time_parts_from_dtstart(rule, expected):
    """dateutil fills in BYHOUR, BYMINUTE and BYSECOND from DTSTART; those aren't written."""
    vevent = vobject.icalendar.RecurringComponent(name="VEVENT")
    vevent.add("dtstart").value = datetime.datetime(2024, 1, 1, 10)
    vevent.add("rrule").value = rule
    rruleset = vevent.rruleset

    vevent.rruleset = rruleset
    assert vevent.rrule.value == expected
    assert list(vevent.rruleset) == list(rruleset)


def test_set_rruleset_all_day_event():
    vevent = vobject.icalendar.RecurringComponent(name="VEVENT")
    vevent.add("dtstart").value = datetime.date(2024, 1, 1)
    vevent.add("rrule").value = "FREQ=DAILY;COUNT=3"

    vevent.rruleset = vevent.rruleset
    assert vevent.rrule.value == "FREQ=DAILY;COUNT=3"
