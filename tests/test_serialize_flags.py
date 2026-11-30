"""serialize() add_implicit= and correct= flags."""

import datetime

import pytest

import vobject
from vobject.base import ValidateError, VObjectError


def _names(text):
    return [line.split(":")[0].split(";")[0] for line in text.split("\r\n") if line]


def _built_card():
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    return card


def test_vcard_add_implicit():
    assert "VERSION" in _names(_built_card().serialize())
    card = _built_card()
    assert "VERSION" not in _names(card.serialize(add_implicit=False, validate=False))
    assert not hasattr(card, "version")


def test_vcard_add_implicit_off_is_checked():
    """validate checks the card as given, so a missing VERSION fails."""
    with pytest.raises(ValidateError, match="VERSION"):
        _built_card().serialize(add_implicit=False)


def _built_calendar():
    cal = vobject.iCalendar()
    event = cal.add("vevent")
    event.add("summary").value = "x"
    event.add("dtstart").value = datetime.datetime(
        2024, 6, 1, 10, tzinfo=datetime.timezone(datetime.timedelta(hours=2))
    )
    alarm = event.add("valarm")
    alarm.add("description").value = "y"
    return cal


def test_icalendar_add_implicit():
    names = _names(_built_calendar().serialize())
    for name in ("PRODID", "VERSION", "UID", "DTSTAMP", "ACTION", "TRIGGER"):
        assert name in names


def test_icalendar_add_implicit_off():
    cal = _built_calendar()
    text = cal.serialize(add_implicit=False, validate=False)
    for name in ("PRODID", "VERSION", "UID", "DTSTAMP", "ACTION", "TRIGGER"):
        assert name not in _names(text)
    assert "BEGIN:VTIMEZONE" not in text
    assert not hasattr(cal, "prodid") and not hasattr(cal.vevent, "uid")


def test_icalendar_add_implicit_off_is_checked():
    with pytest.raises(ValidateError):
        _built_calendar().serialize(add_implicit=False)


EXACT = (
    "BEGIN:VCARD\r\n"
    "VERSION:3.0\r\n"
    "FN:x\r\n"
    "N:x;;;;\r\n"
    "NOTE;ENCODING=8BIT:plain\r\n"
    "PHOTO;BASE64:aGVsbG8=\r\n"
    "END:VCARD\r\n"
)


def test_exact_output():
    """With everything off, a parsed card is written as it is."""
    card = vobject.readOne(EXACT)
    assert card.serialize(add_implicit=False, correct=False, validate=False) == EXACT
    assert card.serialize() != EXACT  # corrected: ENCODING=b, no 8BIT


@pytest.mark.parametrize("params", ["ENCODING=QUOTED-PRINTABLE", "QUOTED-PRINTABLE"])
def test_quoted_printable_cant_be_written_exactly(params):
    card = vobject.readOne(f"BEGIN:VCARD\r\nVERSION:2.1\r\nFN:x\r\nN:x;;;;\r\nNOTE;{params}:a=3Db\r\nEND:VCARD\r\n")
    assert "NOTE:a=b" in card.serialize().split("\r\n")
    with pytest.raises(VObjectError, match="QUOTED-PRINTABLE") as info:
        card.serialize(correct=False)
    assert info.value.lineNumber == 5


def test_quoted_printable_in_component_without_behavior():
    component = vobject.readOne("BEGIN:FOO\r\nNOTE;ENCODING=QUOTED-PRINTABLE:a=3Db\r\nEND:FOO\r\n")
    assert component.serialize() == "BEGIN:FOO\r\nNOTE:a=b\r\nEND:FOO\r\n"
    with pytest.raises(VObjectError):
        component.serialize(correct=False)


class _OldStyleBehavior(vobject.vcard.VCard3_0):
    """A user behavior whose serialize() takes no extra keywords."""

    @classmethod
    def serialize(cls, obj, buf, lineLength, validate):  # pylint: disable=arguments-differ
        return "old-style"


def test_behavior_without_flag_keywords_still_works():
    card = _built_card()
    assert card.serialize(behavior=_OldStyleBehavior) == "old-style"
    with pytest.raises(TypeError):
        card.serialize(behavior=_OldStyleBehavior, add_implicit=False)
