"""RFC 6868 ^-escapes in parameter values: iCalendar 2.0 and vCard 4.0 only."""

import pytest

import vobject
from vobject.base import VObjectError, caretDecode, caretEncode


def _card(*lines, version="4.0"):
    return vobject.readOne(
        f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\n" + "".join(f"{line}\r\n" for line in lines) + "END:VCARD\r\n"
    )


def _calendar(*lines):
    return vobject.readOne(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\nBEGIN:VEVENT\r\nUID:x\r\n"
        "DTSTAMP:20240101T000000Z\r\nDTSTART:20240101T100000Z\r\n"
        + "".join(f"{line}\r\n" for line in lines)
        + "END:VEVENT\r\nEND:VCALENDAR\r\n"
    )


def _lines(component, name, **kwargs):
    text = component.serialize(**kwargs).replace("\r\n ", "")
    return [line for line in text.split("\r\n") if line.startswith(name)]


@pytest.mark.parametrize(
    "encoded,decoded",
    [
        ("^n", "\n"),
        ("^^", "^"),
        ("^'", '"'),
        ("a^b", "a^b"),  # any other ^ is left alone
        ("^N", "^N"),  # only a lower-case n
        ("^^n", "^n"),  # decoded left to right
        ("^", "^"),
        ("x^", "x^"),
        ("no carets", "no carets"),
    ],
)
def test_decode(encoded, decoded):
    assert caretDecode(encoded) == decoded


@pytest.mark.parametrize(
    "value,encoded",
    [("a\nb", "a^nb"), ("a\r\nb", "a^nb"), ("a\rb", "a^nb"), ("^", "^^"), ('"q"', "^'q^'"), ("a^b", "a^^b")],
)
def test_encode(value, encoded):
    assert caretEncode(value) == encoded
    if "\r" not in value:
        assert caretDecode(encoded) == value


def test_rfc_icalendar_example():
    line = "ATTENDEE;CN=George Herman ^'Babe^' Ruth:mailto:babe@example.com"
    cal = _calendar(line)
    assert cal.vevent.attendee.params["CN"] == ['George Herman "Babe" Ruth']
    assert _lines(cal, "ATTENDEE") == [line]


def test_rfc_vcard_example():
    text = 'GEO;X-ADDRESS="Pittsburgh Pirates^n115 Federal St^nPitt\r\n sburgh, PA 15212":geo:40.446816,-80.00566'
    card = _card(text)
    assert card.geo.params["X-ADDRESS"] == ["Pittsburgh Pirates\n115 Federal St\nPittsburgh, PA 15212"]
    assert _lines(card, "GEO") == [text.replace("\r\n ", "")]


def test_unquoted_and_quoted_values():
    card = _card("X-A;X-P=say ^'hi^':v", "X-B;X-P=\"a, ^'b^'\":v")
    assert card.x_a.params["X-P"] == ['say "hi"']
    assert card.x_b.params["X-P"] == ['a, "b"']
    assert _lines(card, "X-B") == ["X-B;X-P=\"a, ^'b^'\":v"]


def test_list_parameter_values():
    card = _card("TEL;TYPE=x^'y,work:tel:1")
    assert card.tel.params["TYPE"] == ['x"y', "work"]
    assert _lines(card, "TEL") == ["TEL;TYPE=x^'y,work:tel:1"]


def test_caret_written_doubled():
    """A ^ is always written as ^^ (RFC 6868), so a^b doesn't come back byte for byte."""
    card = _card("X-A;X-P=a^b:v")
    assert card.x_a.params["X-P"] == ["a^b"]
    assert _lines(card, "X-A") == ["X-A;X-P=a^^b:v"]
    assert vobject.readOne(card.serialize()).x_a.params["X-P"] == ["a^b"]


@pytest.mark.parametrize("value", ['say "hi"', "two\nlines", "two\r\nlines", "a^n literal"])
def test_built_in_code_round_trips(value):
    card = vobject.vCard("4.0")
    card.add("fn").value = "x"
    card.add("x-a").value = "v"
    card.x_a.params["X-P"] = [value]
    expected = value.replace("\r\n", "\n")
    assert vobject.readOne(card.serialize()).x_a.params["X-P"] == [expected]

    cal = _calendar("ATTENDEE:mailto:a@example.com")
    cal.vevent.attendee.params["CN"] = [value]
    assert vobject.readOne(cal.serialize()).vevent.attendee.params["CN"] == [expected]


@pytest.mark.parametrize("version", ["3.0", "2.1"])
def test_older_vcards_unchanged(version):
    """vCard 2.1 and 3.0 don't use RFC 6868: a ^ is a ^."""
    line = "X-A;X-P=say ^'hi^'^n:v"
    card = _card(line, version=version)
    assert card.x_a.params["X-P"] == ["say ^'hi^'^n"]
    assert _lines(card, "X-A") == [line]


@pytest.mark.parametrize("version", ["3.0", "2.1"])
@pytest.mark.parametrize("value,message", [('say "hi"', "Double quotes"), ("two\nlines", "Line breaks")])
def test_older_vcards_cant_write(version, value, message):
    card = vobject.vCard(version)
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    card.add("x-a").value = "v"
    card.x_a.params["X-P"] = [value]
    with pytest.raises(VObjectError, match=message):
        card.serialize(validate=False)
