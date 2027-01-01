import datetime

import pytest

import vobject
from vobject.base import ValidationError


@pytest.mark.parametrize("name", ["RDATE", "EXDATE"])
def test_empty_recurrence_date_is_ignored_only_in_permissive_mode(name):
    source = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:example\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260101T090000\r\nRRULE:FREQ=DAILY;COUNT=2\r\n"
        f"{name}:\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    with pytest.raises(ValidationError, match=name):
        vobject.readOne(source, validate=True)

    event = vobject.readOne(source).vevent
    assert event.contents[name.lower()][0].value == []
    assert list(event.getrruleset()) == [datetime.datetime(2026, 1, day, 9) for day in (1, 2)]
