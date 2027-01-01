"""vCard 2.1 text output: escaping, conforming (ENCODING/CHARSET), and checks."""

import pytest

import vobject
from vobject.base import ValidationError, VObjectError


def _card(version="2.1", *lines):
    return vobject.readOne(
        f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\n"
        + "".join(f"{line}\r\n" for line in lines)
        + "END:VCARD\r\n"
    )


def _built(version="2.1"):
    card = vobject.vCard(version=version)
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    return card


def _lines(card, name, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.startswith(name)]


def _state(card):
    return [
        (line.name, {k: list(v) for k, v in line.params.items()}, list(line.singletonparams)) for line in card.lines()
    ]


# ------------------------------------------------------------------ escaping


@pytest.mark.parametrize("version,written", [("2.1", "NOTE:a, b; c\\\\d"), ("3.0", "NOTE:a\\, b\\; c\\\\d")])
def test_text_escaping_per_version(version, written):
    """2.1 escapes only a backslash in a single value; 3.0 also , and ;."""
    card = _built(version)
    card.add("note").value = "a, b; c\\d"
    assert _lines(card, "NOTE") == [written]
    assert vobject.readOne(card.serialize()).note.value == "a, b; c\\d"


@pytest.mark.parametrize("version,written", [("2.1", "N:Doe\\;Jr;John;;;"), ("3.0", "N:Doe\\;Jr;John;;;")])
def test_compound_escaping_per_version(version, written):
    """A semicolon inside an N component is escaped in both versions."""
    card = _built(version)
    card.n.value = vobject.vcard.Name(family="Doe;Jr", given="John")
    assert _lines(card, "N:") == [written]
    assert vobject.readOne(card.serialize()).n.value.family == "Doe;Jr"


# ---------------------------------------------------- conforming: line breaks


def test_line_break_gets_quoted_printable():
    card = _built()
    card.add("note").value = "line 1\r\nline 2"
    assert _lines(card, "NOTE") == ["NOTE;ENCODING=QUOTED-PRINTABLE:line 1=0D=0Aline 2"]
    again = vobject.readOne(card.serialize(), allowQP=True)
    assert again.note.value == "line 1\r\nline 2"


def test_line_break_and_non_ascii_get_charset():
    card = _built()
    card.add("note").value = "Café\nau lait"
    assert _lines(card, "NOTE") == ["NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=C3=A9=0Aau lait"]


def test_line_break_without_quoted_printable_raises_when_not_conforming():
    card = _built()
    card.add("note").value = "line 1\nline 2"
    for validate in (True, False):
        with pytest.raises(VObjectError):
            card.serialize(conform=False, validate=validate)


def test_line_break_in_compound_value():
    card = _built()
    card.add("adr").value = vobject.vcard.Address(street="1 Main St\nApt 2", city="Town")
    assert _lines(card, "ADR") == ["ADR;ENCODING=QUOTED-PRINTABLE:;;1 Main St=0AApt 2;Town;;;"]


# ----------------------------------------------------- conforming: non-ASCII


def test_non_ascii_gets_8bit_and_utf_8():
    card = _built()
    card.add("note").value = "Café"
    assert _lines(card, "NOTE") == ["NOTE;CHARSET=UTF-8;ENCODING=8BIT:Café"]


def test_non_ascii_with_transfer_encoding_qp():
    card = _built()
    card.add("note").value = "Café"
    assert _lines(card, "NOTE", transfer_encoding="qp") == ["NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=C3=A9"]


def test_transfer_encoding_qp_overrides_valid_8bit():
    card = _card("2.1", "NOTE;CHARSET=UTF-8;ENCODING=8BIT:Café")
    assert _lines(card, "NOTE") == ["NOTE;CHARSET=UTF-8;ENCODING=8BIT:Café"]
    assert _lines(card, "NOTE", transfer_encoding="qp") == ["NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=C3=A9"]


def test_valid_quoted_printable_followed():
    line = "NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=C3=A9"
    card = _card("2.1", line)
    assert _lines(card, "NOTE") == [line]
    assert _lines(card, "NOTE", transfer_encoding="qp") == [line]


def test_non_utf_8_charset_written_as_quoted_printable():
    """A str result is encoded as UTF-8, so ISO-8859-1 8BIT can't be written."""
    card = _card("2.1", "NOTE;CHARSET=ISO-8859-1;ENCODING=8BIT:Café")
    assert _lines(card, "NOTE") == ["NOTE;CHARSET=ISO-8859-1;ENCODING=QUOTED-PRINTABLE:Caf=E9"]
    with pytest.raises(VObjectError, match="QUOTED-PRINTABLE"):
        card.serialize(conform=False)


@pytest.mark.parametrize("charset", ["ISO-8859-1", "utf8", "us-ascii"])
def test_ascii_value_with_any_charset_unchanged(charset):
    card = _card("2.1", f"NOTE;CHARSET={charset}:Smith")
    assert _lines(card, "NOTE") == [f"NOTE;CHARSET={charset}:Smith"]


def test_ascii_text_unchanged():
    card = _card("2.1", "NOTE:plain text, with; punctuation")
    assert _lines(card, "NOTE") == ["NOTE:plain text, with; punctuation"]


def test_binary_and_unknown_encodings_untouched():
    card = _card("2.1", "PHOTO;ENCODING=BASE64;JPEG:aGVsbG8=", "NOTE;ENCODING=X-FOO:Café")
    assert _lines(card, "PHOTO", validate=False) == ["PHOTO;JPEG;ENCODING=BASE64:aGVsbG8="]
    assert _lines(card, "NOTE", validate=False) == ["NOTE;ENCODING=X-FOO:Café"]


def test_not_conforming_writes_non_ascii_as_it_is():
    card = _built()
    card.add("note").value = "Café"
    assert _lines(card, "NOTE", conform=False, validate=False) == ["NOTE:Café"]
    with pytest.raises(ValidationError, match="non-ASCII"):
        card.serialize(conform=False)


def test_serialize_leaves_card_unchanged():
    card = _card("2.1", "NOTE;ENCODING=7BIT:Café", "TITLE;CHARSET=ISO-8859-1:Ingénieur")
    card.add("x-text").value = "a\nb"
    before = _state(card)
    card.serialize()
    card.serialize(transfer_encoding="qp")
    assert _state(card) == before


def test_transfer_encoding_must_be_8bit_or_qp():
    with pytest.raises(ValueError):
        _built().serialize(transfer_encoding="7bit")


def test_3_0_unchanged():
    card = _built("3.0")
    card.add("note").value = "Café\nau lait, ok"
    assert _lines(card, "NOTE", transfer_encoding="qp") == ["NOTE:Café\\nau lait\\, ok"]


# ------------------------------------------------------------------- checks


@pytest.mark.parametrize("value,message", [("a\nb", "line break"), ("Café", "non-ASCII")])
def test_validate_2_1_text(value, message):
    card = _built()
    card.add("note").value = value
    assert not card.validate()
    with pytest.raises(ValidationError, match=message):
        card.validate(raiseException=True)
    card.serialize()  # conforming fixes both


def test_validate_accepts_labelled_text():
    card = _card("2.1", "NOTE;CHARSET=UTF-8;ENCODING=8BIT:Café", "TITLE;ENCODING=QUOTED-PRINTABLE:a=0D=0Ab")
    assert card.validate()


# ------------------------------------------------- no raw line breaks, ever


def test_raw_line_break_never_written():
    """A line break that would end the line early raises in every mode."""
    component = vobject.readOne("BEGIN:FOO\r\nNOTE:x\r\nEND:FOO\r\n")
    component.note.value = "a\r\nINJECTED:yes"
    for conform in (True, False):
        with pytest.raises(VObjectError, match="line break"):
            component.serialize(conform=conform, validate=False)
