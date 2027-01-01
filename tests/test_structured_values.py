"""N and ADR: RFC 9554's extra components, and components beyond those (step 4b)."""

import re

import pytest

import vobject
from vobject.base import ValidationError
from vobject.vcard import Address, Name

N_9554 = "N:Stevenson;John;Philip,Paul;Dr.;Jr.,M.D.,A.C.P.;;Jr."  # RFC 9554 sec. 2.2
N_SURNAME2 = "N:Garcia;Maria;;;;Lopez;III"
ADR_9554 = "ADR:;;Main St 12;Town;;;;;4B;2;12;Main St;;;;;;N"


def _card(*lines, version="4.0"):
    return vobject.readOne(
        f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\n" + "".join(f"{line}\r\n" for line in lines) + "END:VCARD\r\n"
    )


def _lines(card, name, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.startswith(name + ":")]


@pytest.mark.parametrize("line", [N_9554, N_SURNAME2, ADR_9554, "N:Public;John;Quinlan;Mr.;Esq."])
def test_4_0_round_trip(line):
    card = _card(line)
    assert _lines(card, line.split(":")[0]) == [line]


def test_name_fields():
    name = _card(N_SURNAME2).n.value
    assert (name.family, name.given, name.secondary_surname, name.generation) == ("Garcia", "Maria", "Lopez", "III")
    assert name.extra == []
    assert _card(N_9554).n.value.suffix == ["Jr.", "M.D.", "A.C.P."]


def test_address_fields():
    adr = _card(ADR_9554).adr.value
    assert (adr.street, adr.city, adr.floor, adr.street_number, adr.street_name, adr.direction) == (
        "Main St 12",
        "Town",
        "2",
        "12",
        "Main St",
        "N",
    )
    assert adr.apartment == "4B"


def test_built_in_code():
    card = vobject.vCard("4.0")
    card.add("fn").value = "x"
    card.add("n").value = Name(family="Garcia", given="Maria", secondary_surname="Lopez")
    card.add("adr").value = Address(street="Main St 12", city="Town", street_number="12", street_name="Main St")
    assert _lines(card, "N") == ["N:Garcia;Maria;;;;Lopez;"]
    assert _lines(card, "ADR") == ["ADR:;;Main St 12;Town;;;;;;;12;Main St;;;;;;"]


def test_old_components_only_unchanged():
    """Without RFC 9554 components, N and ADR are written with 5 and 7, as before."""
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("n").value = Name("Doe", "Jane")
    card.add("adr").value = Address("1 Main St", "Town")
    assert _lines(card, "N") == ["N:Doe;Jane;;;"]
    assert _lines(card, "ADR") == ["ADR:;;1 Main St;Town;;;"]


def test_positional_arguments_unchanged():
    assert Name("a", "b", "c", "d", "e") == Name(family="a", given="b", additional="c", prefix="d", suffix="e")
    assert Address("s", "c", "r", "p", "n", "b", "x") == Address(
        street="s", city="c", region="r", code="p", country="n", box="b", extended="x"
    )


def test_equality_includes_new_fields():
    assert Name("a") == Name("a")
    assert Name("a") != Name("a", generation="II")
    assert Address("a") != Address("a", floor="2")
    assert Name("a") != Name("a", extra=["x"])
    assert Name("a") != "a"


def test_extra_components_kept():
    card = _card("N:a;b;c;d;e;f;g;h,i;j")
    assert card.n.value.generation == "g"
    assert card.n.value.extra == [["h", "i"], "j"]
    assert _lines(card, "N", validate=False, conform=False) == ["N:a;b;c;d;e;f;g;h,i;j"]
    with pytest.raises(ValidationError, match="N has 9 components, but vCard 4.0 allows at most 7"):
        card.serialize(conform=False)
    assert _lines(card, "N") == ["N:a;b;c;d;e;f;g"]  # conform leaves them out
    assert card.n.value.extra == [["h", "i"], "j"]


@pytest.mark.parametrize(
    "room,written",
    [
        ("", "ADR:;;1 Main St;Sydney;;;"),  # no RFC 9554 component: RFC 6350's 7
        ("4B", "ADR:;;1 Main St;Sydney;;;;4B" + ";" * 10),  # RFC 9554's 18
    ],
)
def test_4_0_conform_leaves_out_components_past_18(room, written, caplog):
    adr = "ADR:" + ";".join(["", "", "1 Main St", "Sydney", "", "", "", room] + [""] * 10 + ["nineteenth"])
    card = _card(adr)
    with caplog.at_level("WARNING", logger="vobject.vcard"):
        assert _all_lines(card) == [written]
    assert "Leaving out ADR's 1 component(s) beyond the 18 vCard 4.0 allows (line 4)" in caplog.text
    assert card.adr.value.extra == ["nineteenth"]


@pytest.mark.parametrize("version", ["3.0", "2.1"])
@pytest.mark.parametrize("line", [N_SURNAME2, ADR_9554])
def test_older_versions_keep_and_report(version, line):
    """
    Extra components are kept when reading: validation reports them;
    validate=False writes them.  (Conforming leaves them out: see below.)
    """
    card = _card(line, version=version)
    name = line.split(":")[0]
    assert _lines(card, name, validate=False, conform=False) == [line]
    with pytest.raises(ValidationError, match=f"{name} has .* components, but vCard {version} allows at most"):
        card.serialize(conform=False)
    with pytest.raises(ValidationError):
        _card(line, version=version).behavior.validate(_card(line, version=version), raiseException=True)
    limit = {"N": 5, "ADR": 7}[name]
    assert _lines(_card(line, version=version), name) == [";".join(line.split(";")[:limit])]


@pytest.mark.parametrize(
    "line,written", [("N:Doe;John;;;;", "N:Doe;John;;;"), ("ADR:;;st;city;;;;;", "ADR:;;st;city;;;")]
)
def test_empty_trailing_components_dropped(line, written):
    """Empty components at the end hold nothing, so they don't make a 3.0 card invalid."""
    card = _card(line, version="3.0")
    assert card.contents[line.split(":")[0].lower()][0].value.extra == []
    assert _lines(card, line.split(":")[0]) == [written]


def test_2_1_extra_components_are_text():
    """vCard 2.1 components aren't lists: a comma is part of the text, extras too."""
    card = _card("N:a;b;c;d;e;f,g", version="2.1")
    assert card.n.value.extra == ["f,g"]
    assert _lines(card, "N", validate=False, conform=False) == ["N:a;b;c;d;e;f,g"]


def test_address_repr():
    assert repr(Address(street="1 Main St", city="Town")) == "<Address: 1 Main St\nTown,  >"


# --- components beyond vCard 2.1's and 3.0's (e.g. Google Contacts' ADR) ----

GOOGLE_ADR = r"item1.ADR;TYPE=WORK:;;1 Main St;Sydney;NSW;2000;Australia;1 Main St\nSydney NSW 2000"


def _all_lines(card, **kwargs):
    text = card.serialize(**kwargs).replace("\r\n ", "").replace("=\r\n", "")
    return [line for line in text.split("\r\n") if "ADR" in line or "LABEL" in line]


GOOGLE_ADR_7 = "item1.ADR;TYPE=WORK:;;1 Main St;Sydney;NSW;2000;Australia"


@pytest.mark.parametrize("version", ["3.0", "2.1"])
def test_older_versions_extra_components_are_extra(version):
    """In 2.1 and 3.0 an eighth ADR component isn't RFC 9554's room: it's an extra."""
    adr = _card(GOOGLE_ADR, version=version).adr.value
    assert adr.country == "Australia" and adr.room == ""
    assert adr.extra == ["1 Main St\nSydney NSW 2000"]
    assert adr.componentCount() == 8
    name = _card("N:a;b;c;d;e;f", version=version).n.value
    assert name.secondary_surname == "" and name.extra == ["f"]


def test_4_0_eighth_component_is_room():
    adr = _card(GOOGLE_ADR).adr.value
    assert adr.room == "1 Main St\nSydney NSW 2000" and adr.extra == []
    assert _all_lines(_card(GOOGLE_ADR)) == [GOOGLE_ADR + ";" * 10]  # RFC 9554: all 18


@pytest.mark.parametrize("version", ["3.0", "2.1"])
def test_reading_strictly_reports_extra_components(version):
    card = f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\n{GOOGLE_ADR}\r\nEND:VCARD\r\n"
    with pytest.raises(ValidationError, match=f"ADR has 8 components, but vCard {version} allows at most 7"):
        vobject.readOne(card, validate=True)
    assert vobject.readOne(card).adr.value.extra  # read leniently by default


@pytest.mark.parametrize(
    "line,error",
    [
        (GOOGLE_ADR, "ADR has 8 components, but vCard 4.0 allows 7 (RFC 6350) or 18 (RFC 9554)"),
        ("N:a;b;c;d;e;f", "N has 6 components, but vCard 4.0 allows 5 (RFC 6350) or 7 (RFC 9554)"),
        (
            "ADR:" + ";".join(["", "", "st", "city"] + [""] * 14 + ["N"]),
            "ADR has 19 components, but vCard 4.0 allows at most 18",
        ),
        ("ADR:;;st;city;;;;;", None),  # empty trailing components
        ("ADR:;;st;city", None),  # fewer than 7: common, and read
        (ADR_9554, None),
        (N_SURNAME2, None),
    ],
)
def test_4_0_reading_strictly(line, error):
    card = f"BEGIN:VCARD\r\nVERSION:4.0\r\nFN:x\r\n{line}\r\nEND:VCARD\r\n"
    if error is None:
        vobject.readOne(card, validate=True)
    else:
        with pytest.raises(ValidationError, match=re.escape(error)):
            vobject.readOne(card, validate=True)
    vobject.readOne(card).serialize(validate=False)  # read leniently by default


@pytest.mark.parametrize("version", ["3.0", "2.1"])
def test_conform_leaves_out_extra_components(version, caplog):
    """No known reader uses them, nor a LABEL (Google, Apple, Thunderbird): left out, with a warning."""
    card = _card(GOOGLE_ADR, version=version)
    with caplog.at_level("WARNING", logger="vobject.vcard"):
        assert _all_lines(card) == [GOOGLE_ADR_7]
    assert f"Leaving out ADR's 1 component(s) beyond the 7 vCard {version} allows (line 4)" in caplog.text
    assert "label" not in card.contents
    vobject.readOne(card.serialize(), validate=True)  # valid


def test_conform_leaves_out_extra_n_components(caplog):
    card = _card("N:a;b;c;d;e;f;g", version="3.0")
    with caplog.at_level("WARNING", logger="vobject.vcard"):
        assert _lines(card, "N") == ["N:a;b;c;d;e"]
    assert "Leaving out N's 2 component(s) beyond the 5 vCard 3.0 allows" in caplog.text


def test_no_warning_without_extra_components(caplog):
    with caplog.at_level("WARNING", logger="vobject.vcard"):
        _card("ADR:;;st;city;;;;;", "N:a;b;;;", version="3.0").serialize()
    assert "Leaving out" not in caplog.text


def test_extra_components_written_without_validating():
    """validate=False writes them as read, e.g. for Thunderbird, which shows them."""
    assert _all_lines(_card(GOOGLE_ADR, version="3.0"), validate=False, conform=False) == [GOOGLE_ADR]


def test_extra_components_round_trip_in_memory():
    """Writing (either way) doesn't change the value: the extras come back the same."""
    card = _card(GOOGLE_ADR, version="3.0")
    for kwargs in ({}, {"validate": False, "conform": False}):
        card.serialize(**kwargs)
        assert card.adr.value.extra == ["1 Main St\nSydney NSW 2000"] and card.adr.value.room == ""
