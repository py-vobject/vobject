import io

import pytest

import vobject
from vobject import encodings


def _line(text):
    return vobject.base.textLineToContentLine(text)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("NOTE:x", None),
        ("NOTE;ENCODING=b:x", encodings.BASE64),
        ("NOTE;ENCODING=B:x", encodings.BASE64),
        ("NOTE;ENCODING=BASE64:x", encodings.BASE64),
        ("NOTE;BASE64:x", encodings.BASE64),
        ("NOTE;ENCODING=QUOTED-PRINTABLE:x", encodings.QUOTED_PRINTABLE),
        ("NOTE;ENCODING=quoted-printable:x", encodings.QUOTED_PRINTABLE),
        ("NOTE;QUOTED-PRINTABLE:x", encodings.QUOTED_PRINTABLE),
        ("NOTE;ENCODING=8BIT:x", None),
        ("NOTE;7BIT:x", None),
        ("NOTE;ENCODING=X-UNKNOWN:x", None),
        ("NOTE;B:x", None),  # a bare B isn't an encoding
        ("NOTE;ENCODING=QUOTED-PRINTABLE;ENCODING=8BIT:x", encodings.QUOTED_PRINTABLE),
        ("NOTE;ENCODING=8BIT,BASE64:x", encodings.BASE64),
        ("NOTE;ENCODING=b;BASE64:x", encodings.BASE64),
    ],
)
def test_transfer_encoding(text, expected):
    assert encodings.transferEncoding(_line(text)) == expected


def test_conflicting_transfer_encodings(caplog):
    assert encodings.transferEncoding(_line("NOTE;ENCODING=BASE64;QUOTED-PRINTABLE:x")) is None
    assert "conflicting ENCODING" in caplog.text


@pytest.mark.parametrize(
    "encoding,text,data",
    [
        (encodings.BASE64, "Q2Fmw6k=", "Café".encode()),
        (encodings.BASE64, "Q2Fm\r\n w6k=", "Café".encode()),
        (encodings.BASE64, "Q2Fmw6k", "Café".encode()),
        (encodings.BASE64, "aGVsbG8", b"hello"),
        (encodings.BASE64, "", b""),
        (encodings.QUOTED_PRINTABLE, "Caf=C3=A9", "Café".encode()),
        (encodings.QUOTED_PRINTABLE, "a=3Db=0D=0Ac", b"a=b\r\nc"),
        (encodings.QUOTED_PRINTABLE, "Café", "Café".encode()),  # raw non-ASCII kept
    ],
)
def test_decode_transfer(encoding, text, data):
    assert encodings.decodeTransfer(text, encoding) == data
    assert encodings.decodeTransfer(text.encode(), encoding) == data


@pytest.mark.parametrize("data", [b"", b"hello", "Café".encode(), bytes(range(256))])
def test_base64_round_trip(data):
    text = encodings.encodeTransfer(data, encodings.BASE64)
    assert isinstance(text, str) and "\n" not in text
    assert encodings.decodeTransfer(text, encodings.BASE64) == data


@pytest.mark.parametrize(
    "data,text",
    [
        (b"plain text; with: punctuation", "plain text; with: punctuation"),
        (b"a=b", "a=3Db"),
        ("Café".encode(), "Caf=C3=A9"),
        (b"line1\r\nline2", "line1=0D=0Aline2"),
        (b"tab\there", "tab\there"),
        (b"trailing space ", "trailing space=20"),
        (b"trailing tab\t", "trailing tab=09"),
        (b"\x00\x7f", "=00=7F"),
        (b"", ""),
    ],
)
def test_encode_quoted_printable(data, text):
    assert encodings.encodeTransfer(data, encodings.QUOTED_PRINTABLE) == text
    assert encodings.decodeTransfer(text, encodings.QUOTED_PRINTABLE) == data


@pytest.mark.parametrize("data", [bytes(range(256)), "日本語のテキスト".encode("shift_jis"), b"x" * 500])
def test_quoted_printable_round_trip(data):
    text = encodings.encodeTransfer(data, encodings.QUOTED_PRINTABLE)
    assert encodings.decodeTransfer(text, encodings.QUOTED_PRINTABLE) == data


def _fold(header, encoded, length=76):
    buf = io.StringIO()
    encodings.foldQuotedPrintable(buf, header, encoded, length)
    return buf.getvalue()


@pytest.mark.parametrize("value", ["x" * 200, "=C3=A9" * 60, "a" + "=C3=A9" * 40 + "b" * 30, ""])
@pytest.mark.parametrize("header", ["NOTE;ENCODING=QUOTED-PRINTABLE:", "X-" + "H" * 80 + ":"])
def test_fold_quoted_printable(header, value):
    folded = _fold(header, value)
    assert folded.endswith("\r\n")
    physical = folded[:-2].split("\r\n")
    for line in physical[:-1]:
        assert line.endswith("=")
    assert all(len(line) <= 76 for line in physical) or len(header) > 75
    assert all(not line.startswith((" ", "\t")) for line in physical[1:])
    # Removing the soft breaks gives back the header and value, with no =XX split.
    assert folded[:-2].replace("=\r\n", "") == header + value
    for line in physical:
        assert not line.rstrip("=").endswith(("=", "=C", "=A"))


def test_fold_quoted_printable_read_back():
    buf = io.StringIO()
    encodings.foldQuotedPrintable(buf, "NOTE;ENCODING=QUOTED-PRINTABLE:", "=C3=A9" * 60)
    lines = list(vobject.base.getLogicalLines(io.StringIO(buf.getvalue()), allowQP=True))
    assert lines == [("NOTE;ENCODING=QUOTED-PRINTABLE:" + "=C3=A9" * 60, 1)]


def test_content_line_no_longer_decodes():
    """
    ContentLine keeps its value as given; decoding happens when a
    component is read.
    """
    line = _line("NOTE;ENCODING=QUOTED-PRINTABLE:a=3Db")
    assert line.value == "a=3Db"
    assert line.params == {"ENCODING": ["QUOTED-PRINTABLE"]}


VCALENDAR_1_0 = (
    "BEGIN:VCALENDAR\r\n"
    "VERSION:1.0\r\n"
    "BEGIN:VEVENT\r\n"
    "DTSTART:20240101T100000Z\r\n"
    "DESCRIPTION;ENCODING=QUOTED-PRINTABLE;CHARSET=UTF-8:Caf=C3=A9 =3D ok\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)


def test_vcalendar_1_0_quoted_printable():
    cal = vobject.readOne(VCALENDAR_1_0)
    assert cal.vevent.description.value == "Café = ok"
    lines = cal.serialize().split("\r\n")
    assert "DESCRIPTION;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=C3=A9 =3D ok" in lines


def test_quoted_printable_in_component_without_behavior():
    component = vobject.readOne("BEGIN:FOO\r\nNOTE;ENCODING=QUOTED-PRINTABLE:a=3Db\r\nEND:FOO\r\n")
    assert component.note.value == "a=b"
    assert component.serialize() == "BEGIN:FOO\r\nNOTE;ENCODING=QUOTED-PRINTABLE:a=3Db\r\nEND:FOO\r\n"


def test_quoted_printable_in_unnamed_top_component():
    component = vobject.readOne("NOTE;ENCODING=QUOTED-PRINTABLE:a=3Db\r\n")
    assert component.note.value == "a=b"
