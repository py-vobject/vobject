"""Reading bytes: per-property charsets, byte order marks, fallback charsets."""

import codecs
import io

import pytest
from test_compatibility import radicale_1238_3  # pylint: disable=import-error

import vobject


def _card(*lines, version="2.1"):
    return (
        b"BEGIN:VCARD\r\nVERSION:"
        + version.encode()
        + b"\r\nFN:x\r\nN:x;;;;\r\n"
        + b"".join(line + b"\r\n" for line in lines)
        + b"END:VCARD\r\n"
    )


def _values(component):
    return [(line.name, repr(line.value)) for line in component.lines()]


# ------------------------------------------------------------------- inputs


@pytest.mark.parametrize("wrap", [bytes, bytearray, io.BytesIO])
def test_bytes_inputs(wrap):
    card = vobject.readOne(wrap(_card("NOTE:Caf\xc3\xa9".encode("latin-1"))))
    assert card.note.value == "Café"


def test_binary_file(tmp_path):
    path = tmp_path / "card.vcf"
    path.write_bytes(_card(b"NOTE;CHARSET=ISO-8859-1;ENCODING=8BIT:Caf\xe9"))
    with open(path, "rb") as f:
        assert vobject.readOne(f).note.value == "Café"


def test_corpus_bytes_equal_str():
    """The 2.1 corpus read as UTF-8 bytes gives the same values as str."""
    from_str = [_values(c) for c in vobject.readComponents(radicale_1238_3)]
    from_bytes = [_values(c) for c in vobject.readComponents(radicale_1238_3.encode("utf-8"))]
    assert from_bytes == from_str


# ----------------------------------------------------- per-property charsets


def test_8bit_in_declared_charset():
    card = vobject.readOne(_card(b"NOTE;CHARSET=ISO-8859-1;ENCODING=8BIT:Caf\xe9"))
    assert card.note.value == "Café"


def test_shift_jis_trail_byte_backslash():
    """
    Shift_JIS's trail bytes include 0x5C ("\\"): the value is decoded before
    backslash escapes are undone, so "表" (0x95 0x5C) survives.
    """
    text = "表示"
    card = vobject.readOne(_card(b"NOTE;CHARSET=SHIFT_JIS;ENCODING=8BIT:" + text.encode("shift_jis")))
    assert card.note.value == text


def test_mixed_charsets_in_one_card():
    card = vobject.readOne(
        _card(
            b"NOTE;CHARSET=ISO-8859-1:Caf\xe9",
            "TITLE;CHARSET=UTF-8:Ingénieur".encode("utf-8"),
            b"X-JP;CHARSET=SHIFT_JIS:" + "日本".encode("shift_jis"),
        )
    )
    assert (card.note.value, card.title.value, card.x_jp.value) == ("Café", "Ingénieur", "日本")


def test_quoted_printable_in_declared_charset():
    card = vobject.readOne(_card(b"NOTE;CHARSET=ISO-8859-1;ENCODING=QUOTED-PRINTABLE:Caf=E9"))
    assert card.note.value == "Café"


def test_non_ascii_parameter_value():
    card = vobject.readOne(_card('X-LOC;X-TITLE="Café Zürich":geo:1,2'.encode("utf-8")))
    assert card.x_loc.params["X-TITLE"] == ["Café Zürich"]


def test_str_input_ignores_8bit_charset():
    """str input is already text, so an 8BIT CHARSET isn't applied (as before)."""
    text = _card(b"NOTE;CHARSET=ISO-8859-1;ENCODING=8BIT:Caf\xc3\xa9").decode("utf-8")
    assert vobject.readOne(text).note.value == "Café"


# --------------------------------------------------------- fallback charsets


def test_outlook_without_charset_uses_cp1252():
    card = vobject.readOne(_card(b"PRODID:-//Microsoft Corporation//Outlook 16.0//EN", b"NOTE:\x93quoted\x94"))
    assert card.note.value == "“quoted”"


def test_apple_without_charset_uses_mac_roman():
    card = vobject.readOne(_card(b"X-ABUID:1234", b"NOTE:Caf\x8e"))
    assert card.note.value == "Café"


def test_default_fallback_cp1252():
    assert vobject.readOne(_card(b"NOTE:Caf\xe9")).note.value == "Café"


@pytest.mark.parametrize("fallback", [["mac_roman"], lambda component: ["mac_roman"]])
def test_fallback_charsets_argument(fallback):
    card = vobject.readOne(_card(b"NOTE:Caf\x8e"), fallback_charsets=fallback)
    assert card.note.value == "Café"


def test_latin_1_last_resort(caplog):
    """cp1252 leaves 0x81 undefined; latin-1 can't fail."""
    card = vobject.readOne(_card(b"NOTE:a\x81b"), fallback_charsets=["ascii"])
    assert card.note.value == "a\x81b"
    assert "latin-1" in caplog.text


def test_unknown_charset_falls_back(caplog):
    card = vobject.readOne(_card(b"NOTE;CHARSET=X-NO-SUCH;ENCODING=8BIT:Caf\xc3\xa9"))
    assert card.note.value == "Café"
    assert "Can't decode NOTE as X-NO-SUCH" in caplog.text
    with pytest.raises(vobject.base.ParseError):
        vobject.readOne(_card(b"NOTE;CHARSET=X-NO-SUCH;ENCODING=8BIT:Caf\xc3\xa9"), validate=True)


@pytest.mark.parametrize("charset", [b"undefined", b"a\0b"])
@pytest.mark.parametrize("encoding,data", [(b"8BIT", b"Caf\xc3\xa9"), (b"QUOTED-PRINTABLE", b"Caf=C3=A9")])
def test_charset_codec_error_falls_back(charset, encoding, data, caplog):
    """Python's "undefined" codec raises UnicodeError, and a NUL in the name ValueError."""
    text = _card(b"NOTE;CHARSET=" + charset + b";ENCODING=" + encoding + b":" + data)
    assert vobject.readOne(text).note.value == "Café"
    assert "Can't decode NOTE as" in caplog.text
    with pytest.raises(vobject.base.ParseError, match="Can't decode NOTE as"):
        vobject.readOne(text, validate=True)


@pytest.mark.parametrize("charset", [b"undefined", b"a\0b"])
def test_base64_charset_codec_error_keeps_bytes(charset, caplog):
    card = vobject.readOne(_card(b"NOTE;CHARSET=" + charset + b";ENCODING=BASE64:Q2Fmw6k="))
    assert card.note.value == "Café".encode()
    assert "Keeping NOTE as bytes" in caplog.text


# -------------------------------------------------------- byte order marks


@pytest.mark.parametrize(
    "bom,codec",
    [
        (codecs.BOM_UTF8, "utf-8"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
        (codecs.BOM_UTF32_LE, "utf-32-le"),
        (codecs.BOM_UTF32_BE, "utf-32-be"),
    ],
)
def test_byte_order_marks(bom, codec):
    text = _card("NOTE:Café 日本".encode("utf-8"), version="3.0").decode("utf-8")
    card = vobject.readOne(bom + text.encode(codec))
    assert card.note.value == "Café 日本"


# --------------------------------------------------------- iCalendar, base64


def test_icalendar_bytes():
    cal = vobject.readOne(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:x\r\nDTSTART:20240101T100000Z\r\n"
        "SUMMARY:Lunch über\r\nATTACH;ENCODING=BASE64;VALUE=BINARY:aGk=\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n".encode()
    )
    assert cal.vevent.summary.value == "Lunch über"


def test_base64_photo_bytes():
    card = vobject.readOne(_card(b"PHOTO;ENCODING=BASE64;JPEG:aGVs", b" bG8="))
    assert card.photo.value == b"hello"


def test_lexical_facts_recorded():
    """Line endings and the longest physical line (octets), for checks later."""
    card = vobject.readOne(b"BEGIN:VCARD\r\nVERSION:3.0\nFN:x\r\nNOTE:" + b"\xc3\xa9" * 40 + b"\r\n b\r\nEND:VCARD\r\n")
    assert card.note.lexical == (frozenset({b"\r\n"}), len(b"NOTE:") + 80)
    assert card.version.lexical == (frozenset({b"\n"}), len(b"VERSION:3.0"))


def test_byte_order_mark_in_text():
    card = vobject.readOne("\ufeff" + _card(version="3.0").decode("utf-8"))
    assert card.fn.value == "x"
