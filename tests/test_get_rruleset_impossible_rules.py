"""getrruleset() refuses rules that dateutil would search without end or in vain."""

import datetime

import pytest

import vobject


def make_event(name, rule):
    event = vobject.iCalendar().add("vevent")
    event.add("dtstart").value = datetime.datetime(2000, 1, 30, 9)
    event.add(name).value = rule
    return event


@pytest.mark.parametrize("name", ["rrule", "exrule"])
@pytest.mark.parametrize(
    "rule",
    [
        "FREQ=YEARLY;INTERVAL=0",
        "FREQ=DAILY;INTERVAL=0;COUNT=3",
        "FREQ=DAILY;INTERVAL=-1",
        "FREQ=DAILY;INTERVAL=1;INTERVAL=0",
        "RRULE:INTERVAL=0;FREQ=DAILY",
        "RRULE:FREQ=DAILY RRULE:INTERVAL=0;FREQ=DAILY",
        "FREQ=YEARLY;INTERVAL=0;BYMONTH=2;BYMONTHDAY=30",
        "FREQ=SECONDLY;BYMONTH=2;BYMONTHDAY=30",
        "FREQ=DAILY;BYMONTH=2;BYMONTHDAY=-30,31",
        "FREQ=MONTHLY;BYMONTH=4,6,9,11;BYMONTHDAY=31",
        "FREQ=DAILY;BYMONTHDAY=32",
        "FREQ=DAILY;BYMONTH=13",
    ],
)
def test_refused(name, rule):
    event = make_event(name, rule)
    for add_rdate in (False, True):
        with pytest.raises(ValueError, match="ecurrence rule"):
            event.getrruleset(addRDate=add_rdate)


@pytest.mark.parametrize(
    "rule, year, month, day",
    [
        ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29", 2000, 2, 29),
        ("FREQ=YEARLY;BYMONTH=2,3;BYMONTHDAY=30", 2000, 3, 30),
        ("FREQ=MONTHLY;BYMONTHDAY=-31", 2000, 3, 1),
        ("FREQ=DAILY;BYMONTHDAY=30,31;BYMONTH=4", 2000, 4, 30),
        ("FREQ=DAILY;INTERVAL=2", 2000, 1, 30),
    ],
)
def test_accepted(rule, year, month, day):
    assert make_event("rrule", rule).getrruleset()[0] == datetime.datetime(year, month, day, 9)


def test_day_taken_from_dtstart():
    """With no BYMONTHDAY, dateutil uses DTSTART's day.  30 February isn't an error then."""
    event = make_event("rrule", "FREQ=YEARLY;BYMONTH=2")
    assert not list(event.getrruleset())


def test_reading_and_writing_are_unaffected():
    event = make_event("rrule", "FREQ=DAILY;INTERVAL=0")
    text = event.serialize(validate=False)
    assert "RRULE:FREQ=DAILY;INTERVAL=0" in text
    assert vobject.readOne(text).rrule.value == "FREQ=DAILY;INTERVAL=0"
