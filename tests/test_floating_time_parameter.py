"""vobject's own note that a time has no time zone isn't written to the calendar."""

import datetime

import pytest

import vobject

FLOATING = datetime.datetime(2026, 1, 1, 9)
NAMES = ["CREATED", "LAST-MODIFIED", "DTSTAMP", "COMPLETED", "TRIGGER"]


def calendar(name, line):
    alarm = ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:x", line, "END:VALARM"]
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//test//EN",
        "BEGIN:VTODO",
        "UID:1",
        *([] if name == "DTSTAMP" else ["DTSTAMP:20260101T000000Z"]),
        *(alarm if name == "TRIGGER" else [line]),
        "END:VTODO",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(lines)


def floating_line(name, parameter=""):
    value_type = ";VALUE=DATE-TIME" if name == "TRIGGER" else ""
    return f"{name}{value_type}{parameter}:20260101T090000"


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("parameter", ["", ";X-VOBJ-FLOATINGTIME-ALLOWED=TRUE"])
def test_not_written_after_reading(name, parameter):
    text = vobject.readOne(calendar(name, floating_line(name, parameter))).serialize()
    assert floating_line(name) in text.splitlines()
    assert "X-VOBJ" not in text


def test_writing_twice_gives_the_same_text():
    cal = vobject.readOne(calendar("CREATED", "CREATED:20260101T000000Z"))
    cal.vtodo.created.value = FLOATING
    cal.vtodo.dtstamp.value = FLOATING
    first = cal.serialize()
    assert "CREATED:20260101T090000" in first.splitlines()
    assert cal.serialize() == first


def test_not_written_after_change_to_utc():
    cal = vobject.readOne(calendar("DTSTAMP", "DTSTAMP:20260101T090000"))
    cal.vtodo.dtstamp.value = FLOATING.replace(tzinfo=datetime.timezone.utc)
    assert "DTSTAMP:20260101T090000Z" in cal.serialize().splitlines()


def test_not_written_after_change_to_duration():
    cal = vobject.readOne(calendar("TRIGGER", floating_line("TRIGGER")))
    cal.vtodo.valarm.trigger.value = datetime.timedelta(minutes=-5)
    assert "TRIGGER:-PT5M" in cal.serialize().splitlines()
