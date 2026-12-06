"""NICKNAME is a comma-separated list of nicknames (RFC 2426 3.1.3, RFC 6350 6.2.3)."""

import pytest

import vobject


def _card(line, version):
    return vobject.readOne(f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\n{line}\r\nEND:VCARD\r\n")


def _nick(card, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.startswith("NICKNAME")]


@pytest.mark.parametrize("version", ["3.0", "4.0"])
def test_list_round_trip(version):
    """Commas between nicknames used to come back escaped, making one nickname of them."""
    card = _card("NICKNAME:Johnny,JQP", version)
    assert card.nickname.value == ["Johnny", "JQP"]
    assert _nick(card) == ["NICKNAME:Johnny,JQP"]


@pytest.mark.parametrize("version", ["3.0", "4.0"])
def test_escaped_comma_is_part_of_a_nickname(version):
    card = _card("NICKNAME:Jim\\, Jimmie,Jimbo", version)
    assert card.nickname.value == ["Jim, Jimmie", "Jimbo"]
    assert _nick(card) == ["NICKNAME:Jim\\, Jimmie,Jimbo"]


def test_single_nickname_is_a_list():
    assert _card("NICKNAME:Robbie", "3.0").nickname.value == ["Robbie"]


@pytest.mark.parametrize("value,line", [(["Johnny", "JQP"], "NICKNAME:Johnny,JQP"), ("Johnny", "NICKNAME:Johnny")])
def test_built_in_code(value, line):
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("nickname").value = value
    assert _nick(card) == [line]


def test_str_from_code_is_one_nickname():
    """A str set from code is a single nickname, commas and all (not a list of its characters)."""
    card = vobject.vCard("4.0")
    card.add("fn").value = "x"
    card.add("nickname").value = "Smith, Jr"
    assert _nick(card) == ["NICKNAME:Smith\\, Jr"]


def test_2_1_unchanged():
    """NICKNAME isn't a vCard 2.1 property: it's left as text (2.1 doesn't escape commas)."""
    card = _card("NICKNAME:Johnny,JQP", "2.1")
    assert card.nickname.value == "Johnny,JQP"
    assert _nick(card) == ["NICKNAME:Johnny,JQP"]


def test_categories_still_a_list():
    card = _card("CATEGORIES:a,b", "3.0")
    assert card.categories.value == ["a", "b"]
