"""vCard 4.0 (RFC 6350): the VCard4_0 behavior, list parameters, ALTID cardinality."""

import pytest

import vobject
from vobject.base import ValidateError
from vobject.vcard import VCard2_1, VCard3_0, VCard4_0


def _card(*lines, version="4.0"):
    return vobject.readOne(
        f"BEGIN:VCARD\r\nVERSION:{version}\r\nFN:x\r\n" + "".join(f"{line}\r\n" for line in lines) + "END:VCARD\r\n"
    )


def _lines(card, name, **kwargs):
    return [line for line in card.serialize(**kwargs).split("\r\n") if line.startswith(name)]


# RFC 6350 section 8.
RFC_EXAMPLE = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nFN:Simon Perreault\r\nN:Perreault;Simon;;;ing. jr,M.Sc.\r\n"
    "BDAY:--0203\r\nANNIVERSARY:20090808T1430-0500\r\nGENDER:M\r\nLANG;PREF=1:fr\r\nLANG;PREF=2:en\r\n"
    "ORG;TYPE=work:Viagenie\r\nADR;TYPE=work:;Suite D2-630;2875 Laurier;\r\n Quebec;QC;G1V 2M2;Canada\r\n"
    'TEL;VALUE=uri;TYPE="work,voice";PREF=1:tel:+1-418-656-9254;ext=102\r\n'
    'TEL;VALUE=uri;TYPE="work,cell,voice,video,text":tel:+1-418-262-6501\r\n'
    "EMAIL;TYPE=work:simon.perreault@viagenie.ca\r\nGEO;TYPE=work:geo:46.772673,-71.282945\r\n"
    "KEY;TYPE=work;VALUE=uri:\r\n http://www.viagenie.ca/simon.perreault/simon.asc\r\nTZ:-0500\r\n"
    "URL;TYPE=home:http://nomis80.org\r\nEND:VCARD\r\n"
)

# The EteSync card from #29.
ETESYNC = (
    "BEGIN:VCARD\r\nVERSION:4.0\r\nPRODID:-//EteSync//com.etesync.syncadapter/2.4.0 ez-vcard/0.11.2\r\n"
    "UID:15176461-89f8-4158-ac27-73865b3ba979\r\nFN:Test Testy\r\nN:Testy;Test;;;\r\n"
    "TEL;TYPE=cell:07123 123123\r\nTEL;TYPE=home:07333 333336\r\nNOTE:This is the notes field\r\n"
    "REV:20240429T002524Z\r\nEND:VCARD\r\n"
)


def test_version_4_0_behavior():
    assert _card().behavior is VCard4_0


@pytest.mark.parametrize("text", [RFC_EXAMPLE, ETESYNC])
def test_samples_read_and_validate(text):
    card = vobject.readOne(text, validate=True)
    assert card.behavior is VCard4_0
    assert vobject.readOne(card.serialize()).fn.value == card.fn.value


# ---------------------------------------------------------- list parameters


@pytest.mark.parametrize(
    "line",
    [
        'TEL;TYPE="work,home,cell":tel:+1',
        'TEL;TYPE="work","home","cell":tel:+1',
        'TEL;TYPE="work,home",cell:tel:+1',
        "TEL;TYPE=work,home,cell:tel:+1",
        "TEL;TYPE=work;TYPE=home;TYPE=cell:tel:+1",
    ],
)
def test_type_values_split_and_written_bare(line):
    card = _card(line)
    assert card.tel.params["TYPE"] == ["work", "home", "cell"]
    assert _lines(card, "TEL") == ["TEL;TYPE=work,home,cell:tel:+1"]
    assert _lines(card, "TEL", conform=False, validate=False) == ["TEL;TYPE=work,home,cell:tel:+1"]


def test_pid_and_sort_as_split():
    card = _card('TEL;PID="1.1,2.1":tel:+1', 'N;SORT-AS="Harten,Rene":van Harten;Rene;;;')
    assert card.tel.params["PID"] == ["1.1", "2.1"]
    assert card.n.params["SORT-AS"] == ["Harten", "Rene"]


def test_other_parameters_keep_quoted_commas():
    card = _card('ADR;LABEL="1 Main St, Town":;;1 Main St;Town;;;', 'X-A;X-P="a,b":v')
    assert card.adr.params["LABEL"] == ["1 Main St, Town"]
    assert card.x_a.params["X-P"] == ["a,b"]
    assert _lines(card, "ADR") == ['ADR;LABEL="1 Main St, Town":;;1 Main St;Town;;;']


def test_list_built_in_code_written_bare():
    card = _card("TEL:tel:+1")
    card.tel.params["TYPE"] = ["work,voice"]
    assert _lines(card, "TEL") == ["TEL;TYPE=work,voice:tel:+1"]
    assert card.tel.params["TYPE"] == ["work,voice"]  # undone afterwards


@pytest.mark.parametrize("version", ["2.1", "3.0"])
def test_quoted_type_unchanged_before_4_0(version):
    card = _card('TEL;TYPE="work,voice":+1', version=version)
    assert card.tel.params["TYPE"] == ["work,voice"]


# ------------------------------------------------------- ALTID cardinality


@pytest.mark.parametrize(
    "lines",
    [
        # RFC 6350 5.4's legal examples.
        ["N;ALTID=1;LANGUAGE=jp:山田;太郎;;;", "N;ALTID=1;LANGUAGE=en:Yamada;Taro;;;"],
        ["TITLE;ALTID=1;LANGUAGE=fr:Patron", "TITLE;ALTID=1;LANGUAGE=en:Boss", "TITLE;ALTID=2;LANGUAGE=en:Chief"],
        # "Legal but questionable" ones.
        [
            "N;ALTID=1;LANGUAGE=jp:山田;太郎;;;",
            "N;ALTID=1;LANGUAGE=en:Yamada;Taro;;;",
            "N;ALTID=1;LANGUAGE=en:Smith;John;;;",
        ],
        ["N;ALTID=1;LANGUAGE=en:Smith;John;;;", "N;ALTID=1;LANGUAGE=en:Smith;John;;;"],
        # The same ALTID on different properties is fine.
        ["N;ALTID=1:Smith;John;;;", "PRODID;ALTID=1:-//a//EN"],
    ],
)
def test_altid_alternatives_count_once(lines):
    assert _card(*lines).validate(raiseException=True)


@pytest.mark.parametrize(
    "lines",
    [
        ["N;ALTID=1;LANGUAGE=jp:山田;太郎;;;", "N:Yamada;Taro;;;"],  # RFC 6350 5.4's illegal example
        ["N;ALTID=1:Smith;John;;;", "N;ALTID=2:Doe;Jane;;;"],
        ["N:Smith;John;;;", "N:Doe;Jane;;;"],
    ],
)
def test_two_logical_n_is_invalid(lines):
    with pytest.raises(ValidateError, match="more than 1 N"):
        _card(*lines).validate(raiseException=True)


def test_altid_ignored_before_4_0():
    card = _card("N;ALTID=1:Smith;John;;;", "N;ALTID=1:Doe;Jane;;;", version="3.0")
    with pytest.raises(ValidateError, match="more than 1 N"):
        card.validate(raiseException=True)


def test_empty_altid_is_a_value():
    assert _card("N;ALTID=:Smith;John;;;", "N;ALTID=:Doe;Jane;;;").validate()


# ---------------------------------------------- internal TYPE/PREF readers


@pytest.mark.parametrize(
    "behavior,line,types,preference",
    [
        (VCard2_1, "TEL;WORK;PREF;VOICE:+1", {"work", "pref", "voice"}, 1),
        (VCard2_1, "TEL;TYPE=WORK:+1", {"work"}, None),
        (VCard3_0, "TEL;TYPE=work,pref,voice:+1", {"work", "pref", "voice"}, 1),
        (VCard3_0, "TEL;TYPE=WORK;TYPE=voice:+1", {"work", "voice"}, None),
        (VCard4_0, "TEL;TYPE=work,voice;PREF=1:tel:+1", {"work", "voice"}, 1),
        (VCard4_0, "TEL;TYPE=work;PREF=50:tel:+1", {"work"}, 50),
        (VCard4_0, "TEL;TYPE=work;PREF=500:tel:+1", {"work"}, None),
    ],
)
def test_types_and_preference(behavior, line, types, preference):
    card = _card(line, version=behavior.versionString)
    assert behavior.typesOf(card.tel) == types
    assert behavior.preferenceOf(card.tel) == preference
