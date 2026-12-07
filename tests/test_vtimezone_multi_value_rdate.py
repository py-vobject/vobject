import datetime

import vobject

# Italy's 1971 and 1972 clock changes, written the way icalendar's
# add_missing_timezones() writes them: one RDATE line per observance, with
# every transition date on it.
SOURCE = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
    "BEGIN:VTIMEZONE\r\nTZID:Europe/Rome\r\n"
    "BEGIN:DAYLIGHT\r\nDTSTART:19710523T000000\r\n"
    "RDATE:19710523T000000,19720528T000000\r\n"
    "TZNAME:CEST\r\nTZOFFSETFROM:+0100\r\nTZOFFSETTO:+0200\r\nEND:DAYLIGHT\r\n"
    "BEGIN:STANDARD\r\nDTSTART:19710926T010000\r\n"
    "RDATE:19710926T010000,19721001T010000\r\n"
    "TZNAME:CET\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\nEND:STANDARD\r\n"
    "END:VTIMEZONE\r\nEND:VCALENDAR\r\n"
)

ONE_HOUR = datetime.timedelta(hours=1)
TWO_HOURS = datetime.timedelta(hours=2)


def _offsets(tzinfo):
    return [
        tzinfo.utcoffset(datetime.datetime(1971, 7, 1, 12)),
        tzinfo.utcoffset(datetime.datetime(1971, 12, 1, 12)),
        # Only the second value on each RDATE line gives these two.
        tzinfo.utcoffset(datetime.datetime(1972, 5, 27, 12)),
        tzinfo.utcoffset(datetime.datetime(1972, 7, 1, 12)),
        tzinfo.utcoffset(datetime.datetime(1972, 9, 30, 12)),
        tzinfo.utcoffset(datetime.datetime(1972, 10, 2, 12)),
    ]


EXPECTED = [TWO_HOURS, ONE_HOUR, ONE_HOUR, TWO_HOURS, TWO_HOURS, ONE_HOUR]


def test_every_rdate_value_of_an_observance_is_a_transition():
    vtimezone = vobject.readOne(SOURCE).vtimezone
    assert _offsets(vtimezone.gettzinfo()) == EXPECTED


def test_the_vtimezone_parses_to_native():
    calendar = vobject.readOne(SOURCE)
    calendar.vtimezone.transformToNative()
    assert _offsets(calendar.vtimezone.tzinfo) == EXPECTED


def test_multi_value_rdate_survives_a_round_trip():
    calendar = vobject.readOne(SOURCE)
    reparsed = vobject.readOne(calendar.serialize())
    assert _offsets(reparsed.vtimezone.gettzinfo()) == EXPECTED
