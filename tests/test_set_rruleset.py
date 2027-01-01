"""Setting a component's rruleset (RecurringComponent.setrruleset())."""

import datetime

import dateutil.rrule
import pytest

import vobject


@pytest.mark.parametrize(
    "rule, expected",
    [
        ("FREQ=MONTHLY;COUNT=3;BYDAY=1MO", "FREQ=MONTHLY;COUNT=3;BYDAY=1MO"),
        ("FREQ=MONTHLY;COUNT=3;BYDAY=-1FR", "FREQ=MONTHLY;COUNT=3;BYDAY=-1FR"),
        ("FREQ=YEARLY;COUNT=3;BYMONTH=11;BYDAY=4TH", "FREQ=YEARLY;COUNT=3;BYDAY=4TH;BYMONTH=11"),
        ("FREQ=MONTHLY;COUNT=4;BYDAY=MO,2TU", "FREQ=MONTHLY;COUNT=4;BYDAY=MO,2TU"),
    ],
)
def test_set_rruleset_with_ordinal_byday(rule, expected):
    """
    An ordinal BYDAY, such as the first Monday of the month, is written as
    "1MO".  Setting the rruleset used to raise TypeError.
    """
    vevent = vobject.icalendar.RecurringComponent(name="VEVENT")
    vevent.add("dtstart").value = datetime.datetime(2024, 1, 1, 9)
    vevent.add("rrule").value = rule
    rruleset = vevent.rruleset

    vevent.rruleset = rruleset
    assert vevent.rrule.value == expected
    assert list(vevent.rruleset) == list(rruleset)


def test_set_rruleset_built_in_code_with_ordinal_byday():
    dtstart = datetime.datetime(2024, 1, 1, 9)
    rruleset = dateutil.rrule.rruleset()
    rruleset.rrule(
        dateutil.rrule.rrule(dateutil.rrule.MONTHLY, byweekday=dateutil.rrule.FR(-1), count=3, dtstart=dtstart)
    )
    vevent = vobject.icalendar.RecurringComponent(name="VEVENT")
    vevent.add("dtstart").value = dtstart

    vevent.rruleset = rruleset
    assert vevent.rrule.value == "FREQ=MONTHLY;COUNT=3;BYDAY=-1FR"
    assert list(vevent.rruleset) == [
        datetime.datetime(2024, 1, 26, 9),
        datetime.datetime(2024, 2, 23, 9),
        datetime.datetime(2024, 3, 29, 9),
    ]


@pytest.mark.parametrize(
    "dtstart, rule",
    [
        # Friday the 13th: BYMONTHDAY equals DTSTART's day, but BYDAY is also given
        (datetime.datetime(2026, 2, 13, 9), "FREQ=MONTHLY;COUNT=3;BYDAY=FR;BYMONTHDAY=13"),
        (datetime.datetime(2026, 3, 1, 9), "FREQ=YEARLY;COUNT=3;BYDAY=SU;BYMONTHDAY=1"),
        # BYMONTH equals DTSTART's month, but BYMONTHDAY or BYYEARDAY is also given
        (datetime.datetime(2026, 3, 1, 9), "FREQ=YEARLY;COUNT=3;BYMONTHDAY=5;BYMONTH=3"),
        (datetime.datetime(2026, 3, 1, 9), "FREQ=YEARLY;COUNT=3;BYMONTH=3;BYYEARDAY=60"),
        # BYMONTHDAY equals DTSTART's day, but without BYMONTH it's every month
        (datetime.datetime(2026, 3, 5, 9), "FREQ=YEARLY;COUNT=3;BYMONTHDAY=5"),
        # BYDAY equals DTSTART's weekday, but another BY part is also given
        (datetime.datetime(2026, 2, 13, 9), "FREQ=WEEKLY;COUNT=3;BYDAY=FR;BYMONTHDAY=13"),
        (datetime.datetime(2026, 2, 27, 9), "FREQ=WEEKLY;COUNT=3;BYDAY=FR;BYMONTHDAY=-2"),
        (datetime.datetime(2026, 2, 13, 9), "FREQ=WEEKLY;COUNT=3;BYDAY=FR;BYYEARDAY=44,45"),
        (datetime.datetime(2026, 2, 13, 9), "FREQ=WEEKLY;COUNT=3;BYDAY=FR;BYWEEKNO=7"),
    ],
)
def test_set_rruleset_keeps_parts_matching_dtstart(dtstart, rule):
    """
    dateutil fills in BYMONTHDAY (and BYMONTH for YEARLY), or BYDAY for
    WEEKLY, from DTSTART only when none of BYDAY, BYMONTHDAY, BYYEARDAY and
    BYWEEKNO is given, so one that matches DTSTART alongside another of
    those is part of the rule and must be written.
    """
    vevent = vobject.icalendar.RecurringComponent(name="VEVENT")
    vevent.add("dtstart").value = dtstart
    vevent.add("rrule").value = rule
    rruleset = vevent.rruleset

    vevent.rruleset = rruleset
    assert vevent.rrule.value == rule
    assert list(vevent.rruleset) == list(rruleset)


@pytest.mark.parametrize(
    "dtstart, rule",
    [
        (datetime.datetime(2026, 2, 13, 9), "FREQ=MONTHLY;COUNT=3"),
        (datetime.datetime(2026, 3, 1, 9), "FREQ=YEARLY;COUNT=3"),
        (datetime.datetime(2026, 2, 13, 9), "FREQ=WEEKLY;COUNT=3"),
    ],
)
def test_set_rruleset_leaves_out_parts_filled_in_from_dtstart(dtstart, rule):
    vevent = vobject.icalendar.RecurringComponent(name="VEVENT")
    vevent.add("dtstart").value = dtstart
    vevent.add("rrule").value = rule
    rruleset = vevent.rruleset

    vevent.rruleset = rruleset
    assert vevent.rrule.value == rule
