import datetime

import vobject


def test_rdate_period_starts_and_durations_survive_round_trip():
    source = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:example\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260101T090000Z\r\nRRULE:FREQ=DAILY;COUNT=1\r\n"
        "RDATE;VALUE=PERIOD:20260102T090000Z/PT45M,20260103T090000Z/20260103T110000Z\r\n"
        "END:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    calendar = vobject.readOne(source, validate=True)
    expected = [datetime.datetime(2026, 1, day, 9, tzinfo=datetime.timezone.utc) for day in (1, 2, 3)]
    assert list(calendar.vevent.getrruleset()) == expected

    reparsed = vobject.readOne(calendar.serialize(), validate=True)
    assert reparsed.vevent.rdate.value == calendar.vevent.rdate.value
    assert list(reparsed.vevent.getrruleset()) == expected
