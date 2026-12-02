"""URI value types in vCard 3.0 and the vCard 4.0 extension RFCs (step 4b2)."""

import pytest

import vobject
from vobject.values import Uri
from vobject.vcard import unescapeUri


def _card(*lines, version="3.0"):
    return vobject.readOne(
        f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\nN:x;;;;\r\n"
        + "".join(f"{line}\r\n" for line in lines)
        + "END:VCARD\r\n"
    )


def _name(line):
    return line.split(":")[0].split(";")[0]


def _lines(card, name, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.split(":")[0].split(";")[0] == name]


@pytest.mark.parametrize(
    "line",
    [
        "URL:http://x/a,b;c",  # RFC 2426
        "SOURCE:ldap://ldap.example.com/cn=Babs%20Jensen,%20o=Babsco,%20c=US",  # RFC 2425
        "IMPP;TYPE=personal,pref:xmpp:alice@example.com,x",  # RFC 4770
        "FBURL;PREF:http://www.example.com/busy/janedoe,x",  # RFC 2739
        "CALADRURI:mailto:janedoe@example.com,x",
        "CAPURI:http://cap.example.com/a,b",
        "CALURI:http://cal.example.com/calA;b",
    ],
)
def test_3_0_uris(line):
    """vCard 3.0 URI properties are written as they are (they used to get \\, added)."""
    card = _card(line)
    value = card.contents[_name(line).lower()][0].value
    assert type(value) is Uri
    assert _lines(card, _name(line)) == [line]


@pytest.mark.parametrize(
    "line", ["ORG-DIRECTORY:http://directory.example.com/a,b", "CONTACT-URI:https://example.com/contact?a=1,2"]
)
def test_4_0_extension_uris(line):
    """RFC 6715's ORG-DIRECTORY and RFC 8605's CONTACT-URI are URIs."""
    card = _card(line, version="4.0")
    assert type(card.contents[_name(line).lower()][0].value) is Uri
    assert _lines(card, _name(line)) == [line]


def test_4_0_deathdate_not_escaped():
    card = _card("DEATHDATE;VALUE=text:circa 1800, maybe", "BIRTHPLACE:Babies'R'Us, Hospital", version="4.0")
    assert card.deathdate.value == "circa 1800, maybe"
    assert _lines(card, "DEATHDATE") == ["DEATHDATE;VALUE=text:circa 1800\\, maybe"]
    assert _lines(card, "BIRTHPLACE") == ["BIRTHPLACE:Babies'R'Us\\, Hospital"]
    assert _lines(_card("DEATHDATE:--0203", version="4.0"), "DEATHDATE") == ["DEATHDATE:--0203"]


@pytest.mark.parametrize("version", ["3.0", "4.0"])
@pytest.mark.parametrize(
    "line,written",
    [
        ("URL:http\\://x/a\\,b", "URL:http://x/a,b"),
        ("URL:http://x/a\\;b\\\\c", "URL:http://x/a;b\\c"),
        (
            "PHOTO;VALUE=uri:data:image/png\\;base64\\,iVBORw0KGgo=",
            "PHOTO;VALUE=uri:data:image/png;base64,iVBORw0KGgo=",
        ),
    ],
)
def test_over_escaped_uris_repaired(version, line, written):
    """A backslash can't be in a URI, so text escapes in one are removed."""
    card = _card(line, version=version)
    value = card.contents[_name(line).lower()][0].value
    assert "\\," not in value and "\\:" not in value and "\\;" not in value
    assert _lines(card, _name(line)) == [written]


def test_4_0_photo_written_by_old_vobject_repaired():
    """vobject before #202 wrote 4.0 data: URIs with text escapes."""
    card = _card("PHOTO:data:image/png\\;base64\\,iVBORw0KGgo=", version="4.0")
    assert card.photo.value == "data:image/png;base64,iVBORw0KGgo="
    assert _lines(card, "PHOTO") == ["PHOTO:data:image/png;base64,iVBORw0KGgo="]


@pytest.mark.parametrize(
    "value,expected", [("plain", "plain"), ("a\\,b\\;c\\:d\\\\e", "a,b;c:d\\e"), ("a\\nb", "a\\nb"), ("x\\", "x\\")]
)
def test_unescape_uri(value, expected):
    assert unescapeUri(value) == expected


def test_value_text_overrides_3_0_default():
    card = _card("URL;VALUE=text:not, a uri")
    assert type(card.url.value) is str
    assert card.url.value == "not, a uri"
    assert _lines(card, "URL", validate=False) == ["URL;VALUE=text:not\\, a uri"]


def test_3_0_text_still_escaped():
    card = _card("NOTE:a\\, b", "X-FOO:http://x/a\\,b")
    assert card.note.value == "a, b"
    assert _lines(card, "NOTE") == ["NOTE:a\\, b"]
    assert _lines(card, "X-FOO") == ["X-FOO:http://x/a\\,b"]


def test_2_1_uris():
    """vCard 2.1 URLs are URIs too: written as they are, over-escaping repaired."""
    card = _card("URL:http://x/a,b", "URL:http\\://x/c", version="2.1")
    values = [line.value for line in card.contents["url"]]
    assert [type(v) for v in values] == [Uri, Uri]
    assert values == ["http://x/a,b", "http://x/c"]
    assert _lines(card, "URL") == ["URL:http://x/a,b", "URL:http://x/c"]


def test_built_in_code():
    card = vobject.vCard()
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    card.add("url").value = "http://x/a,b;c"
    assert _lines(card, "URL") == ["URL:http://x/a,b;c"]
