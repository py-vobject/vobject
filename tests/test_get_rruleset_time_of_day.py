"""getrruleset() must give the same result whatever time of day it runs at."""

import datetime

import pytest

import vobject

EVENT = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//vobject//tests//EN
BEGIN:VEVENT
UID:time-of-day@example.com
DTSTAMP:20260101T000000Z
DTSTART:{dtstart}
RRULE:{rrule}
END:VEVENT
END:VCALENDAR
"""

UTC = datetime.timezone.utc


# Each rule's BYHOUR or BYMINUTE values are only reachable from some hours or
# minutes. The two-hourly rules are reachable from opposite hours, so a reader
# that checks them against the current time rejects one of the pair whenever
# the tests run.
@pytest.mark.parametrize(
    "dtstart, rrule, expected",
    [
        (
            "20260105T080000",
            "FREQ=HOURLY;INTERVAL=2;BYHOUR=8,10,12;COUNT=3",
            [datetime.datetime(2026, 1, 5, hour) for hour in (8, 10, 12)],
        ),
        (
            "20260105T090000",
            "FREQ=HOURLY;INTERVAL=2;BYHOUR=9,11,13;COUNT=3",
            [datetime.datetime(2026, 1, 5, hour) for hour in (9, 11, 13)],
        ),
        (
            "20260105T080000Z",
            "FREQ=HOURLY;INTERVAL=2;BYHOUR=8,10,12;UNTIL=20260105T120000Z",
            [datetime.datetime(2026, 1, 5, hour, tzinfo=UTC) for hour in (8, 10, 12)],
        ),
        (
            "20260105T090000Z",
            "FREQ=HOURLY;INTERVAL=2;BYHOUR=9,11,13;UNTIL=20260105T130000Z",
            [datetime.datetime(2026, 1, 5, hour, tzinfo=UTC) for hour in (9, 11, 13)],
        ),
        (
            "20260105T090000",
            "FREQ=MINUTELY;INTERVAL=15;BYMINUTE=0,15,30,45;COUNT=4",
            [datetime.datetime(2026, 1, 5, 9, minute) for minute in (0, 15, 30, 45)],
        ),
    ],
)
def test_get_rruleset_does_not_check_rule_against_current_time(dtstart, rrule, expected):
    event = vobject.readOne(EVENT.format(dtstart=dtstart, rrule=rrule)).vevent

    assert list(event.getrruleset()) == expected
