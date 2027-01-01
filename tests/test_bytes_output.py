"""Writing bytes: serialize_to_bytes(), binary buffers, per-property and object charsets."""

import io

import pytest
from test_compatibility import radicale_1238_3  # pylint: disable=import-error

import vobject
from vobject.base import ValidationError, VObjectError


def _card(*lines, version="2.1"):
    return (
        b"BEGIN:VCARD\r\nVERSION:"
        + version.encode()
        + b"\r\nFN:x\r\nN:x;;;;\r\n"
        + b"".join(line + b"\r\n" for line in lines)
        + b"END:VCARD\r\n"
    )


def _lines(data, name):
    return [line for line in data.split(b"\r\n") if line.startswith(name)]


# ------------------------------------------------------------- the API, #84

LONG_CARD = (
    "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Surname\\, Firstname\r\nN:Surname;Firstname;;;\r\n"
    "ADR;TYPE=work:;;Street str. 13\\, 12345 City\\, Deutschland;;;;\r\n"
    "NOTE:" + "a long note with café " * 6 + "\r\nEND:VCARD\r\n"
)
QP_CARD = (
    "BEGIN:VCARD\r\nVERSION:2.1\r\nFN:x\r\nN:x;;;;\r\n"
    "NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=C3=A9 " + "x" * 80 + "\r\nEND:VCARD\r\n"
)


@pytest.mark.parametrize("text", [LONG_CARD, QP_CARD])
def test_binary_outputs_match_utf_8(text, tmp_path):
    """#84: folded and quoted-printable lines to bytes, every way."""
    card = vobject.readOne(text)
    expected = card.serialize().encode("utf-8")
    assert card.serialize_to_bytes() == expected

    stream = io.BytesIO()
    assert card.serialize(buf=stream) is stream
    assert stream.getvalue() == expected
    stream = io.BytesIO()
    assert card.serialize_to_bytes(stream) is stream
    assert stream.getvalue() == expected

    array = bytearray(b"before:")
    assert card.serialize_to_bytes(array) is array
    assert array == b"before:" + expected

    path = tmp_path / "out.vcf"
    with open(path, "wb") as f:
        card.serialize(buf=f)
    assert path.read_bytes() == expected


def test_serialize_to_str_and_text_buf():
    card = vobject.readOne(LONG_CARD)
    assert card.serialize_to_str() == card.serialize()
    text = io.StringIO()
    card.serialize(buf=text)
    assert text.getvalue() == card.serialize()


@pytest.mark.parametrize("buf", [b"", memoryview(bytearray(10)), io.StringIO(), "x"])
def test_serialize_to_bytes_bad_buf(buf):
    with pytest.raises(TypeError, match="bytearray or a binary stream"):
        vobject.readOne(LONG_CARD).serialize_to_bytes(buf)


def test_charset_needs_bytes_output():
    with pytest.raises(ValueError, match="only for bytes output"):
        vobject.readOne(LONG_CARD).serialize(charset="latin-1")


def test_corpus_bytes_equal_utf_8_str():
    """Where everything is UTF-8, bytes output is the str output encoded."""
    for card in vobject.readComponents(radicale_1238_3):
        assert card.serialize_to_bytes() == card.serialize().encode("utf-8")


# --------------------------------------------------------- per-property CHARSET


def test_2_1_8bit_charset_raw_in_bytes():
    """ISO-8859-1 8BIT: raw bytes in bytes output, QP in str output."""
    line = b"NOTE;CHARSET=ISO-8859-1;ENCODING=8BIT:Caf\xe9"
    card = vobject.readOne(_card(line))
    assert _lines(card.serialize_to_bytes(), b"NOTE") == [line]
    assert _lines(card.serialize().encode(), b"NOTE") == [b"NOTE;CHARSET=ISO-8859-1;ENCODING=QUOTED-PRINTABLE:Caf=E9"]
    assert _lines(card.serialize_to_bytes(conform=False), b"NOTE") == [line]
    with pytest.raises(VObjectError, match="QUOTED-PRINTABLE"):
        card.serialize(conform=False)


def test_shift_jis_folded_between_characters():
    text = "日本語のテキスト" * 6
    card = vobject.readOne(_card(b"NOTE;CHARSET=SHIFT_JIS;ENCODING=8BIT:" + text.encode("shift_jis")))
    out = card.serialize_to_bytes()
    assert all(len(line) <= 75 for line in out.split(b"\r\n"))
    assert vobject.readOne(out).note.value == text


def test_mixed_charsets_round_trip():
    data = _card(
        b"NOTE;CHARSET=ISO-8859-1;ENCODING=8BIT:Caf\xe9",
        "TITLE;CHARSET=UTF-8;ENCODING=8BIT:Ingénieur".encode(),
        b"X-JP;CHARSET=SHIFT_JIS;ENCODING=8BIT:" + "日本".encode("shift_jis"),
    )
    assert vobject.readOne(data).serialize_to_bytes() == data


def test_unencodable_value_raises():
    card = vobject.readOne(_card(b"NOTE;CHARSET=ISO-8859-1;ENCODING=8BIT:x"))
    card.note.value = "日本"
    with pytest.raises(VObjectError, match="Can't encode NOTE as ISO-8859-1"):
        card.serialize_to_bytes()


# ----------------------------------------------------- 3.0 per-property CHARSET


THREE_O_CHARSET = b"NOTE;CHARSET=ISO-8859-1:Caf\xe9"


def test_3_0_charset_dropped_by_conform():
    """RFC 2426 has no per-property CHARSET: conforming writes the value in the object charset."""
    card = vobject.readOne(_card(THREE_O_CHARSET, version="3.0"))
    assert card.note.value == "Café"
    assert _lines(card.serialize_to_bytes(), b"NOTE") == ["NOTE:Café".encode()]
    assert _lines(card.serialize().encode(), b"NOTE") == ["NOTE:Café".encode()]
    assert "CHARSET" in card.note.params  # undone afterwards


def test_3_0_charset_kept_without_validate():
    card = vobject.readOne(_card(THREE_O_CHARSET, version="3.0"))
    assert _lines(card.serialize_to_bytes(conform=False, validate=False), b"NOTE") == [THREE_O_CHARSET]


def test_3_0_charset_is_an_error_when_checking():
    card = vobject.readOne(_card(THREE_O_CHARSET, version="3.0"))
    with pytest.raises(ValidationError, match="CHARSET isn't allowed"):
        card.serialize_to_bytes(conform=False)
    with pytest.raises(ValidationError, match="CHARSET isn't allowed"):
        vobject.readOne(_card(THREE_O_CHARSET, version="3.0"), validate=True)


# --------------------------------------------------------------- object charset


def test_3_0_object_charset_round_trip():
    big5 = "臺北市"
    data = _card(b"NOTE:" + big5.encode("big5"), version="3.0")
    card = vobject.readOne(data, charset="big5")
    assert card.note.value == big5
    assert card.serialize_to_bytes(charset="big5") == data


def test_2_1_object_charset_for_values_without_charset():
    data = _card(b"NOTE;ENCODING=8BIT:Caf\xe9", b"TITLE;CHARSET=UTF-8;ENCODING=8BIT:" + "Ingé".encode())
    card = vobject.readOne(data, charset="latin-1")
    assert (card.note.value, card.title.value) == ("Café", "Ingé")
    assert card.serialize_to_bytes(charset="latin-1") == data


def test_2_1_object_charset_quoted_printable():
    card = vobject.readOne(_card(b"NOTE;ENCODING=QUOTED-PRINTABLE:Caf=E9"), charset="latin-1")
    assert card.note.value == "Café"
    assert _lines(card.serialize_to_bytes(charset="latin-1"), b"NOTE") == [b"NOTE;ENCODING=QUOTED-PRINTABLE:Caf=E9"]


def test_object_charset_ignored_for_str_input():
    card = vobject.readOne(_card(b"NOTE:Caf\xc3\xa9", version="3.0").decode(), charset="latin-1")
    assert card.note.value == "Café"


@pytest.mark.parametrize("bad", ["utf-16", "cp037", "x-no-such"])
def test_object_charset_must_be_ascii_compatible(bad):
    with pytest.raises(ValueError):
        vobject.readOne(_card(b"NOTE:x", version="3.0"), charset=bad)
    with pytest.raises(ValueError):
        vobject.readOne(_card(b"NOTE:x", version="3.0")).serialize_to_bytes(charset=bad)


@pytest.mark.parametrize("charset", ["x-no-such", "undefined", "a\0b"])
@pytest.mark.parametrize("encoding", ["8BIT", "QUOTED-PRINTABLE", "BASE64"])
def test_unusable_property_charset_raises_vobjecterror(charset, encoding):
    card = vobject.readOne(_card(b"NOTE:x"))
    card.note.params["CHARSET"] = [charset]
    card.note.params["ENCODING"] = [encoding]
    with pytest.raises(vobject.base.VObjectError, match="Can't encode NOTE as"):
        card.serialize_to_bytes()


CALENDAR = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\nBEGIN:VEVENT\r\nUID:x\r\n"
    "DTSTAMP:20240101T000000Z\r\nDTSTART:20240101T100000Z\r\nSUMMARY:über\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)


def test_object_charset_doesnt_apply_to_icalendar():
    """iCalendar is UTF-8: charset= is ignored, or raises when validating."""
    data = CALENDAR.encode()
    assert vobject.readOne(data, charset="latin-1").vevent.summary.value == "über"
    with pytest.raises(ValidationError, match="doesn't apply"):
        vobject.readOne(data, charset="latin-1", validate=True)
    cal = vobject.readOne(CALENDAR)
    assert cal.serialize_to_bytes(charset="latin-1", validate=False) == cal.serialize().encode()
    with pytest.raises(ValidationError, match="doesn't apply"):
        cal.serialize_to_bytes(charset="latin-1")


def test_icalendar_bytes():
    cal = vobject.readOne(CALENDAR)
    assert cal.serialize_to_bytes() == cal.serialize().encode("utf-8")


# ------------------------------------------------------------ 2.1 parameters


def test_2_1_non_ascii_parameter_value():
    card = vobject.readOne(_card('X-LOC;X-TITLE="Café":x'.encode()))
    with pytest.raises(ValidationError, match="non-ASCII parameter"):
        card.serialize_to_bytes()
    assert _lines(card.serialize_to_bytes(validate=False), b"X-LOC") == ["X-LOC;X-TITLE=Café:x".encode()]
    card3 = vobject.readOne(_card('X-LOC;X-TITLE="Café":x'.encode(), version="3.0"))
    assert _lines(card3.serialize_to_bytes(), b"X-LOC") == ["X-LOC;X-TITLE=Café:x".encode()]
