"""Writing ORG (RFC 2426 3.5.5, RFC 6350 6.6.4)."""

import pytest

import vobject


def card(version):
    result = vobject.vCard(version)
    result.add("n").value = vobject.vcard.Name("Doe", "Jo")
    result.add("fn").value = "Jo Doe"
    return result


@pytest.mark.parametrize("version", ["2.1", "3.0", "4.0"])
def test_org_set_to_a_string(version):
    vcard = card(version)
    vcard.add("org").value = "Acme"
    assert "\r\nORG:Acme\r\n" in vcard.serialize()
    assert vobject.readOne(vcard.serialize()).org.value == ["Acme"]


def test_string_is_one_component():
    vcard = card("3.0")
    vcard.add("org").value = "Smith; Jones, Ltd"
    assert "\r\nORG:Smith\\; Jones\\, Ltd\r\n" in vcard.serialize()
    assert vobject.readOne(vcard.serialize()).org.value == ["Smith; Jones, Ltd"]


def test_org_lists_are_written_as_before():
    vcard = card("3.0")
    vcard.add("org").value = ["Acme", "Sales"]
    vcard.add("org").value = ("Other", "")
    vcard.add("org").value = []
    text = vcard.serialize()
    assert "\r\nORG:Acme;Sales\r\nORG:Other;\r\nORG:\r\n" in text
