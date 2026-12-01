"""N and ADR: RFC 9554's extra components, and components beyond those (step 4b)."""

import pytest

import vobject
from vobject.base import ValidateError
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
    assert _lines(card, "N", validate=False) == ["N:a;b;c;d;e;f;g;h,i;j"]
    with pytest.raises(ValidateError, match="N has 9 components, but vCard 4.0 allows at most 7"):
        card.serialize()


@pytest.mark.parametrize("version", ["3.0", "2.1"])
@pytest.mark.parametrize("line", [N_SURNAME2, ADR_9554])
def test_older_versions_keep_and_report(version, line):
    """Extra components aren't dropped: validation reports them; validate=False writes them."""
    card = _card(line, version=version)
    name = line.split(":")[0]
    assert _lines(card, name, validate=False) == [line]
    with pytest.raises(ValidateError, match=f"{name} has .* components, but vCard {version} allows at most"):
        card.serialize()
    with pytest.raises(ValidateError):
        _card(line, version=version).behavior.validate(_card(line, version=version), raiseException=True)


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
    assert card.n.value.secondary_surname == "f,g"
    assert _lines(card, "N", validate=False) == ["N:a;b;c;d;e;f,g;"]  # padded, as short values are


def test_address_repr():
    assert repr(Address(street="1 Main St", city="Town")) == "<Address: 1 Main St\nTown,  >"
