"""tools/anonymize_vcard.py: personal values replaced, everything else kept."""

import importlib.util
import pathlib
import re
import subprocess
import sys
import unicodedata

import pytest
from test_compatibility import (  # pylint: disable=import-error
    radicale_0731,
    radicale_1238_0,
    radicale_1238_1,
    radicale_1238_2,
    radicale_1238_3,
)
from test_vcard40_samples import SAMPLES  # pylint: disable=import-error

import vobject

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "anonymize_vcard.py"
_spec = importlib.util.spec_from_file_location("anonymize_vcard", SCRIPT)
anonymize_vcard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(anonymize_vcard)


def _anonymize(data, seed=1, **kwargs):
    anonymizer = anonymize_vcard.Anonymizer(seed=seed, **kwargs)
    return anonymize_vcard.anonymize(data, anonymizer), anonymizer.report


def _physical(data):
    """The length and line ending of every physical line."""
    pieces = re.split(rb"(\r\n|\r|\n)", data)
    return [(len(pieces[i]), pieces[i + 1] if i + 1 < len(pieces) else b"") for i in range(0, len(pieces), 2)]


def _shape(data):
    """What vobject reads: each card's properties, groups, parameter names and structured component counts."""
    shape = []
    for card in vobject.readComponents(data):
        lines = []
        for line in card.lines():
            value = line.value
            parts = len(vars(value)) if hasattr(value, "__dict__") else (len(value) if isinstance(value, list) else 1)
            lines.append((line.name, line.group, sorted(line.params), sorted(line.singletonparams), parts))
        shape.append(sorted(lines, key=repr))
    return shape


CORPUS = {
    "radicale_0731": radicale_0731,
    "radicale_1238_0": radicale_1238_0,
    "radicale_1238_1": radicale_1238_1,
    "radicale_1238_2": radicale_1238_2,
    "radicale_1238_3": radicale_1238_3,
    **{f"sample_{name}": text for name, text in SAMPLES.items()},
    "radicale_1587_file": (ROOT / "test_files" / "radicale-1587.vcf").read_bytes(),
}


@pytest.mark.parametrize("name", sorted(CORPUS))
def test_corpus_structure_kept(name):
    """Same bytes per line and line endings, and vobject reads the same structure."""
    data = CORPUS[name]
    data = data.encode("utf-8") if isinstance(data, str) else data
    out, report = _anonymize(data)
    assert len(out) == len(data)
    assert _physical(out) == _physical(data)
    assert _shape(out) == _shape(data)
    assert out != data
    assert not report["warnings"]


@pytest.mark.parametrize("name", sorted(CORPUS))
def test_corpus_personal_values_changed(name):
    data = CORPUS[name]
    data = data.encode("utf-8") if isinstance(data, str) else data
    out, _report = _anonymize(data)
    before = list(vobject.readComponents(data))
    after = list(vobject.readComponents(out))
    for card, anonymized in zip(before, after):
        for prop in ("fn", "email"):
            for line, new in zip(card.contents.get(prop, []), anonymized.contents.get(prop, [])):
                if any(c.isalnum() for c in str(line.value)):
                    assert new.value != line.value
        assert anonymized.version.value == card.version.value


def _card(*lines, version="3.0"):
    body = b"".join(line + b"\r\n" for line in lines)
    return b"BEGIN:VCARD\r\nVERSION:" + version.encode() + b"\r\nFN:x\r\nN:x;;;;\r\n" + body + b"END:VCARD\r\n"


def _line(data, name):
    return [line for line in data.split(b"\r\n") if line.split(b":")[0].split(b";")[0] == name][0]


def test_charsets_keep_byte_lengths_and_encodability():
    data = _card(
        b"NOTE;CHARSET=ISO-8859-1;ENCODING=8BIT:Caf\xe9 cr\xe8me",
        b"TITLE;CHARSET=SHIFT_JIS;ENCODING=8BIT:" + "日本語のテキスト".encode("shift_jis"),
        "ORG;CHARSET=UTF-8;ENCODING=8BIT:Müller Ελλάδα Москва 서울".encode(),
        version="2.1",
    )
    out, report = _anonymize(data)
    assert _physical(out) == _physical(data)
    note = _line(out, b"NOTE").split(b":", 1)[1].decode("iso-8859-1")
    assert note != "Café crème" and not note[3].isascii() and note[3].islower() and note[3].isalpha()
    title = _line(out, b"TITLE").split(b":", 1)[1].decode("shift_jis")
    assert title != "日本語のテキスト" and len(title) == 8
    org = _line(out, b"ORG").split(b":", 1)[1].decode("utf-8")
    words = org.split(" ")
    assert [w.isascii() for w in words] == [False, False, False, False]
    scripts = [{unicodedata.name(c).split()[0] for c in word if c.isalpha()} for word in words]
    assert scripts == [{"LATIN"}, {"GREEK"}, {"CYRILLIC"}, {"HANGUL"}]
    assert [w[0].isupper() for w in words[:3]] == [True, True, True]
    assert not report["undecodable"]


def test_shift_jis_trail_byte_backslash_kept():
    """A Shift_JIS character whose second byte is "\\" is replaced by another such character."""
    so = "ソ".encode("shift_jis")  # 0x83 0x5C
    assert so[1:] == b"\\"
    out, _report = _anonymize(_card(b"NOTE;CHARSET=SHIFT_JIS;ENCODING=8BIT:" + so * 3, version="2.1"))
    value = _line(out, b"NOTE").split(b":", 1)[1]
    assert value[1::2] == b"\\\\\\"
    assert value.decode("shift_jis") != "ソソソ"


def test_quoted_printable_soft_break_across_a_character():
    """A UTF-8 character split by a soft line break is still replaced by one of the same length."""
    data = _card(
        b"N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=E5=B1=B1=E7=94=B0;=E5=A4=AA=E9=\r\n=83=8E;;;", version="2.1"
    )
    out, _report = _anonymize(data)
    assert _physical(out) == _physical(data)
    name = vobject.readOne(out).contents["n"][1].value  # [0] is _card's own N
    assert len(name.family) == 2 and name.family != "山田"
    assert len(name.given) == 2 and name.given != "太郎"


def test_object_charset_and_undecodable_bytes():
    data = _card(b"NOTE;ENCODING=8BIT:Caf\xe9", version="2.1")
    out, report = _anonymize(data, default_charset="cp1252")
    assert not report["undecodable"]
    assert _line(out, b"NOTE").split(b":", 1)[1].decode("cp1252") != "Café"
    out, report = _anonymize(data)  # not UTF-8: the byte is replaced at random
    assert report["undecodable"] == 1
    assert len(out) == len(data)


def _group_and_member(uid):
    return (
        _card(b"UID:urn:uuid:" + uid.lower(), b"NOTE:Jane Doe")
        + b"BEGIN:VCARD\r\nVERSION:4.0\r\nKIND:group\r\nFN:Doe Family\r\nMEMBER:urn:uuid:"
        + uid.lower()
        + b"\r\nEND:VCARD\r\n"
    )


def test_uuids_consistent_words_not():
    """By default UUIDs still match up, but each occurrence of a word is replaced independently."""
    uid = b"6F2B3C4D-1234-4ABC-8DEF-0123456789AB"
    out, _report = _anonymize(_group_and_member(uid))
    cards = list(vobject.readComponents(out))
    assert cards[1].member.value == cards[0].uid.value
    assert cards[0].uid.value.startswith("urn:uuid:") and uid.lower().decode() not in cards[0].uid.value
    assert cards[1].fn.value.split(" ")[0] != cards[0].note.value.split(" ")[1]
    # the same word, many times: almost never the same replacement twice
    out, _report = _anonymize(_card(*[b"NOTE:Kensington"] * 20))
    notes = [line for line in out.split(b"\r\n") if line.startswith(b"NOTE:")]
    assert len(set(notes)) > 15


def test_consistent_option():
    """--consistent: the same word is replaced the same way, so FN still matches N."""
    uid = b"6F2B3C4D-1234-4ABC-8DEF-0123456789AB"
    out, _report = _anonymize(_group_and_member(uid), consistent=True)
    cards = list(vobject.readComponents(out))
    assert cards[1].member.value == cards[0].uid.value
    doe = cards[0].note.value.split(" ")[1]
    assert cards[1].fn.value.split(" ")[0] == doe != "Doe"


def test_system_random_unless_seeded():
    assert isinstance(anonymize_vcard.Anonymizer().random, anonymize_vcard.random.SystemRandom)
    assert not isinstance(anonymize_vcard.Anonymizer(seed=1).random, anonymize_vcard.random.SystemRandom)


def test_never_the_original_character():
    anonymizer = anonymize_vcard.Anonymizer(seed=5)
    for char in "aZ5éЖ漢":
        assert all(anonymizer.replace_char(char, "utf-8") != char for _ in range(200))


def test_seed():
    data = CORPUS["sample_full"].encode()
    assert _anonymize(data, seed=3)[0] == _anonymize(data, seed=3)[0]
    assert _anonymize(data, seed=3)[0] != _anonymize(data, seed=4)[0]


def test_kept_values_and_parameters():
    data = _card(
        b"PRODID:-//Apple Inc.//iOS 17.0//EN",
        b"item1.TEL;TYPE=CELL,pref:+1 555 0100",
        b"item1.X-ABLabel:_$!<Mobile>!$_",
        b"item2.X-ABLabel:Grandma's phone",
        b'N;SORT-AS="Doe,Jane":Doe;Jane;;;',
        b"EMAIL;TYPE=INTERNET,x-Private:jane@example.com",
        b"NOTE:a\\, b\\nc",
        b"X-ADDRESSBOOKSERVER-KIND:group",
        b"item3.X-ABADR:us",
        b"IMPP;X-SERVICE-TYPE=AIM:aim:janedoe",
        b"FN;DERIVED=TRUE:Jane Doe",
        version="3.0",
    )
    out, _report = _anonymize(data)
    assert _line(out, b"PRODID") == b"PRODID:-//Apple Inc.//iOS 17.0//EN"
    assert _line(out, b"X-ADDRESSBOOKSERVER-KIND") == b"X-ADDRESSBOOKSERVER-KIND:group"
    assert _line(out, b"item3.X-ABADR") == b"item3.X-ABADR:us"
    impp = _line(out, b"IMPP")
    assert impp.startswith(b"IMPP;X-SERVICE-TYPE=AIM:aim:") and b"janedoe" not in impp
    derived = [line for line in out.split(b"\r\n") if line.startswith(b"FN;")][0]
    assert derived.startswith(b"FN;DERIVED=TRUE:") and b"Jane" not in derived
    tel = _line(out, b"item1.TEL")
    assert tel.startswith(b"item1.TEL;TYPE=CELL,pref:+") and tel != b"item1.TEL;TYPE=CELL,pref:+1 555 0100"
    assert re.fullmatch(rb"item1\.TEL;TYPE=CELL,pref:\+\d \d{3} \d{4}", tel)
    assert _line(out, b"item1.X-ABLabel") == b"item1.X-ABLabel:_$!<Mobile>!$_"
    assert _line(out, b"item2.X-ABLabel") != b"item2.X-ABLabel:Grandma's phone"
    n = [line for line in out.split(b"\r\n") if line.startswith(b"N;")][0]
    assert n.startswith(b'N;SORT-AS="') and b"Doe" not in n and b"Jane" not in n
    email = _line(out, b"EMAIL")
    assert email.startswith(b"EMAIL;TYPE=INTERNET,x-") and b"Private" not in email and b"jane" not in email
    assert re.fullmatch(rb"[a-z]+@[a-z]+\.[a-z]+", email.split(b":", 1)[1])
    note = _line(out, b"NOTE").split(b":", 1)[1]
    assert re.fullmatch(rb"[a-z]\\, [a-z]\\n[a-z]", note)


@pytest.mark.parametrize(
    "line,prefix",
    [
        (b"URL:http\\://www.example.com/jane", b"URL:http\\://"),  # Google Contacts
        (b"URL:https://www.example.com/jane", b"URL:https://"),
        (b"UID:urn\\:uuid\\:jane-doe", b"UID:urn\\:uuid\\:"),
    ],
)
def test_uri_scheme_kept(line, prefix):
    out, _report = _anonymize(_card(line, version="3.0"))
    new = _line(out, line.split(b":", 1)[0])
    assert new.startswith(prefix) and b"jane" not in new and b"example" not in new
    assert len(new) == len(line)


def test_google_categories_kept():
    data = _card(b"CATEGORIES:myContacts,starred,Family\\,Friends,Work", version="3.0")
    out, _report = _anonymize(data)
    new = _line(out, b"CATEGORIES")
    assert new.startswith(b"CATEGORIES:myContacts,starred,")
    rest = new[len(b"CATEGORIES:myContacts,starred,") :]
    assert re.fullmatch(rb"[A-Za-z]{6}\\,[A-Za-z]{7},[A-Za-z]{4}", rest)
    assert b"Family" not in rest and b"Work" not in rest


def test_rfc6868_escapes_kept_in_parameters():
    data = _card(b"ADR;LABEL=\"Main Street 1^nSpringfield ^'Home^' ^^ x^Nz\":;;Main Street 1;;;;", version="4.0")
    out, _report = _anonymize(data)
    label = _line(out, b"ADR").split(b"LABEL=")[1].split(b":")[0]
    assert re.fullmatch(
        rb'"[A-Za-z]{4} [A-Za-z]{6} \d\^n[A-Za-z]{11} \^\'[A-Za-z]{4}\^\' \^\^ [A-Za-z]\^N[A-Za-z]"', label
    )
    assert b"Springfield" not in label
    card = vobject.readOne(out.decode())
    assert card.adr.params["LABEL"][0].count("\n") == 1


def test_carets_not_escapes_in_property_values():
    data = _card(b"NOTE:a^nb", version="4.0")
    out, _report = _anonymize(data)
    assert re.fullmatch(rb"NOTE:[A-Za-z]\^[A-Za-z]{2}", _line(out, b"NOTE"))


def test_keep_option():
    data = _card(b"NOTE;X-SECRET=hidden:Exactly this", b"TITLE:Boss")
    out, report = _anonymize(data, keep=["note"])
    assert _line(out, b"NOTE") == b"NOTE;X-SECRET=hidden:Exactly this"
    assert _line(out, b"TITLE") != b"TITLE:Boss"
    assert report["kept"]["NOTE"] == 1


@pytest.mark.parametrize(
    "value,pattern",
    [
        (b"1996-04-15", rb"(\d{4})-(\d{2})-(\d{2})"),
        (b"19960415", rb"(\d{4})(\d{2})(\d{2})"),
        (b"--0415", rb"--(\d{2})(\d{2})"),
        (b"1996-04-15T10:30:00Z", rb"(\d{4})-(\d{2})-(\d{2})T\d{2}:\d{2}:\d{2}Z"),
    ],
)
def test_dates_stay_valid(value, pattern):
    out, _report = _anonymize(_card(b"BDAY:" + value))
    new = _line(out, b"BDAY").split(b":", 1)[1]
    assert re.fullmatch(pattern, new) and new != value
    card = vobject.readOne(out)
    assert card.bday.value.to_python() is not None or new.startswith(b"--")


@pytest.mark.parametrize(
    "line,pattern",
    [
        (b"REV:2024-01-01T00:00:00Z", rb"REV:(\d{4})-(\d{2})-(\d{2})T\d{2}:\d{2}:\d{2}Z"),
        (b"CREATED:20131205T003214Z", rb"CREATED:(\d{4})(\d{2})(\d{2})T\d{6}Z"),
        (b"item1.X-ABDATE;TYPE=PREF:2015-03-25", rb"item1\.X-ABDATE;TYPE=PREF:(\d{4})-(\d{2})-(\d{2})"),
        (b"X-CREATED:2015-03-25T16:45:12Z", rb"X-CREATED:(\d{4})-(\d{2})-(\d{2})T\d{2}:\d{2}:\d{2}Z"),
    ],
)
def test_dates_in_any_property(line, pattern):
    """Timestamps and X- dates are replaced, and stay valid dates."""
    out, _report = _anonymize(_card(line))
    new = _line(out, line.split(b":")[0].split(b";")[0])
    match = re.fullmatch(pattern, new)
    assert match and new != line
    year, month, day = (int(g) for g in match.groups())
    assert 1 <= month <= 12 and 1 <= day <= 28 and year >= 1940


def test_dates_kept_with_keep_option():
    out, _report = _anonymize(_card(b"REV:2024-01-01T00:00:00Z"), keep=["REV"])
    assert _line(out, b"REV") == b"REV:2024-01-01T00:00:00Z"


def test_apple_birthday_without_a_year():
    out, _report = _anonymize(_card(b"BDAY;X-APPLE-OMIT-YEAR=1604:1604-02-14"))
    bday = _line(out, b"BDAY")
    assert (
        re.fullmatch(rb"BDAY;X-APPLE-OMIT-YEAR=1604:1604-\d{2}-\d{2}", bday)
        and bday != b"BDAY;X-APPLE-OMIT-YEAR=1604:1604-02-14"
    )


def test_phone_country_code_not_zero():
    data = _card(*[b"TEL:+1 555 0100"] * 50, b"TEL:tel:+1-555-0100")
    out, _report = _anonymize(data)
    tels = [line for line in out.split(b"\r\n") if line.startswith(b"TEL:")]
    assert len(tels) == 51 and not any(b"+0" in tel for tel in tels)


def test_geo_in_range():
    for value in (b"GEO:geo:46.772673,-71.282945", b"GEO:37.386013;-122.082932"):
        out, _report = _anonymize(_card(value, version="4.0" if b"geo:" in value else "3.0"))
        numbers = [float(n) for n in re.findall(rb"-?\d+\.\d+", _line(out, b"GEO"))]
        assert -90 <= numbers[0] <= 90 and -180 <= numbers[1] <= 180
        assert _line(out, b"GEO") != value


def test_base64_and_data_uris():
    data = _card(
        b"PHOTO;ENCODING=b;TYPE=JPEG:/9j/4AAQSkZJRgABAQ",
        b"  AAAQABAAD/2wBD==",
        b"LOGO:data:image/png;base64,iVBORw0KGgo=",
        version="3.0",
    )
    out, _report = _anonymize(data)
    assert _physical(out) == _physical(data)
    assert b"/9j/4AAQ" not in out and b"iVBORw0KGgo" not in out
    assert _line(out, b"LOGO").startswith(b"LOGO:data:image/png;base64,")
    assert b"AAAQABAAD" not in out and b"==\r\n" in out


@pytest.mark.parametrize(
    "data,message",
    [
        (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n", "iCalendar"),
        ("BEGIN:VCARD\r\n".encode("utf-16"), "UTF-16"),
    ],
)
def test_unsupported_input(data, message):
    with pytest.raises(ValueError, match=message):
        _anonymize(data)


def test_command_line(tmp_path):
    source = tmp_path / "in.vcf"
    source.write_bytes(_card(b"NOTE:Private note"))
    result = subprocess.run([sys.executable, str(SCRIPT), "--seed", "1", str(source)], capture_output=True, check=True)
    assert b"Private" not in result.stdout and len(result.stdout) == source.stat().st_size
    assert b"Check the output before sharing it." in result.stderr
    piped = subprocess.run(
        [sys.executable, str(SCRIPT), "--seed", "1", "--quiet"],
        input=source.read_bytes(),
        capture_output=True,
        check=True,
    )
    assert piped.stdout == result.stdout and piped.stderr == b""
