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
