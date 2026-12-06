import io

import pytest

import vobject

ics_text = (
    "BEGIN:VCALENDAR\r\n"
    "BEGIN:VEVENT\r\n"
    "SUMMARY;blah=hi!:Bastille Day Party\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)


def test_read_components():
    """
    Test if reading components correctly
    """
    cal = next(vobject.readComponents(io.StringIO(ics_text)))

    assert str(cal) == "<VCALENDAR| [<VEVENT| [<SUMMARY{'BLAH': ['hi!']}[]Bastille Day Party>]>]>"
    assert str(cal.vevent.summary) == "<SUMMARY{'BLAH': ['hi!']}[]Bastille Day Party>"


def test_parse_line():
    """
    Test line parsing
    """
    assert vobject.base.parseLine("BLAH:") == ("BLAH", [], "", None)
    assert vobject.base.parseLine("RDATE:VALUE=DATE:19970304,19970504,19970704,19970904") == (
        "RDATE",
        [],
        "VALUE=DATE:19970304,19970504,19970704,19970904",
        None,
    )
    assert vobject.base.parseLine(
        'DESCRIPTION;ALTREP="http://www.wiz.org":The Fall 98 Wild Wizards Conference - - Las Vegas, NV, USA'
    ) == (
        "DESCRIPTION",
        [["ALTREP", "http://www.wiz.org"]],
        "The Fall 98 Wild Wizards Conference - - Las Vegas, NV, USA",
        None,
    )
    assert vobject.base.parseLine("EMAIL;PREF;INTERNET:john@nowhere.com") == (
        "EMAIL",
        [["PREF"], ["INTERNET"]],
        "john@nowhere.com",
        None,
    )
    assert vobject.base.parseLine('EMAIL;TYPE="blah",hah;INTERNET="DIGI",DERIDOO:john@nowhere.com') == (
        "EMAIL",
        [["TYPE", "blah", "hah"], ["INTERNET", "DIGI", "DERIDOO"]],
        "john@nowhere.com",
        None,
    )
    assert vobject.base.parseLine("item1.ADR;type=HOME;type=pref:;;Reeperbahn 116;Hamburg;;20359;") == (
        "ADR",
        [["type", "HOME"], ["type", "pref"]],
        ";;Reeperbahn 116;Hamburg;;20359;",
        "item1",
    )
    with pytest.raises(vobject.base.ParseError):
        vobject.base.parseLine(":")


def test_contentline_parameter_getattr():
    cl = vobject.base.textLineToContentLine("NAME;P1=P1V1,P1V2;P2=P2V1;P3;P4:VALUE\r\n")
    assert cl.p1_param == "P1V1"
    assert cl.p2_param == "P2V1"
    assert cl.p3_param == "P3"
    assert cl.p4_param == "P4"
    assert cl.p1_paramlist == ["P1V1", "P1V2"]
    assert cl.p2_paramlist == ["P2V1"]
    assert cl.p3_paramlist is None
    assert cl.p4_paramlist is None


def test_contentline_parameter_setattr():
    cl = vobject.base.textLineToContentLine("NAME:VALUE\r\n")
    assert len(cl.params) == 0
    assert len(cl.singletonparams) == 0

    cl.p1_param = None
    assert len(cl.singletonparams) == 1
    assert cl.singletonparams[0] == "P1"

    cl.p2_param = None
    assert len(cl.singletonparams) == 2
    assert cl.singletonparams[0] == "P1"
    assert cl.singletonparams[1] == "P2"

    cl.p3_param = "P3V1"
    assert len(cl.params) == 1
    assert "P3" in cl.params
    assert cl.params["P3"] == ["P3V1"]

    cl.p3_param = "P3V2"
    assert len(cl.params) == 1
    assert "P3" in cl.params
    assert cl.params["P3"] == ["P3V2"]

    cl.p3_param = ["P3V1", "P3V2"]
    assert len(cl.params), 1
    assert "P3" in cl.params, True
    assert cl.params["P3"], ["P3V1", "P3V2"]

    cl.p4_paramlist = ["P4V1", "P4V2"]
    assert len(cl.params), 2
    assert "P4" in cl.params, True
    assert cl.params["P4"], ["P4V1", "P4V2"]

    with pytest.raises(vobject.base.VObjectError) as error:
        cl.p4_paramlist = None
    assert error.value.msg == "Cannot set standalone parameter using _paramlist suffix"
    assert cl.params["P4"] == ["P4V1", "P4V2"]

    with pytest.raises(vobject.base.VObjectError) as error:
        cl.p4_paramlist = ("no", "nein", "non", "nyet")
    assert error.value.msg == "Parameter list set to a non-list"
    assert cl.params["P4"] == ["P4V1", "P4V2"]


def test_contentline_parameter_delattr():
    cl = vobject.base.textLineToContentLine("NAME;P1=P1V1,P1V2;P2=P2V1;P3;P4:VALUE\r\n")
    assert len(cl.params) == 2
    assert "P1" in cl.params
    assert cl.params["P1"] == ["P1V1", "P1V2"]
    assert "P2" in cl.params
    assert cl.params["P2"] == ["P2V1"]

    assert len(cl.singletonparams) == 2
    assert "P3" in cl.singletonparams
    assert "P4" in cl.singletonparams

    del cl.p4_param
    assert len(cl.singletonparams) == 1
    assert "P3" in cl.singletonparams
    assert "P4" not in cl.singletonparams

    with pytest.raises(AttributeError) as error:
        del cl.p4_param
    assert error.value.args[0] == "P4"

    with pytest.raises(vobject.base.VObjectError):
        del cl.p3_paramlist

    del cl.p3_param
    assert len(cl.singletonparams) == 0

    del cl.p1_param
    assert len(cl.params) == 1

    del cl.p2_paramlist
    assert len(cl.params) == 0


def test_fold_one_line_counts_bytes():
    """
    A line under 75 characters but over 75 octets must still be folded
    """
    line = "SUMMARY:" + "é" * 40  # 48 characters, 88 octets
    buf = io.StringIO()
    vobject.base.foldOneLine(buf, line)
    folded = buf.getvalue()

    physical = folded.split("\r\n")[:-1]
    assert len(physical) == 2
    assert all(len(part.encode("utf-8")) <= 75 for part in physical)
    assert folded.replace("\r\n ", "") == line + "\r\n"


def _fold_char_by_char(line, length=75):
    """Fold line one character at a time: as many whole characters as fit."""
    out = []
    counter = 0
    for char in line:
        size = len(char.encode("utf-8"))
        if counter + size > length:
            out.append("\r\n ")
            counter = 1
        out.append(char)
        counter += size
    return "".join(out) + "\r\n"


@pytest.mark.parametrize(
    "line",
    [
        "A" * 74,
        "A" * 75,
        "A" * 76,
        "A" * 149,
        "A" * 150,
        "SUMMARY:" + "é" * 200,
        "NOTE:" + "a€😀é" * 120,
        "X:" + "😀" * 37 + "é" * 3 + "z" * 70,
        "ab😀😀😀",
        "😀😀😀abc",
    ],
)
@pytest.mark.parametrize("length", [75, 10, 4, 3, 2, 1])
def test_fold_one_line_matches_char_by_char(line, length):
    """Folding stops before the first character that would not fit, as it always has."""
    buf = io.StringIO()
    vobject.base.foldOneLine(buf, line, length)
    assert buf.getvalue() == _fold_char_by_char(line, length)


def _fold_bytes_char_by_char(parts, length):
    """foldBytes() one character at a time, each counted in its own charset."""
    out = []
    counter = 0
    for text, charset in parts:
        for char in text:
            chunk = char.encode(charset)
            if counter + len(chunk) > length:
                out.append(b"\r\n ")
                counter = 1
            out.append(chunk)
            counter += len(chunk)
    return b"".join(out) + b"\r\n"


class _BoundedBytesIO(io.BytesIO):
    """Fails instead of growing without end when folding does not advance."""

    def write(self, b):
        if self.tell() + len(b) > 100_000:
            raise AssertionError("folding wrote far more than the input")
        return super().write(b)


@pytest.mark.parametrize(
    "parts",
    [
        [("ATTACH;ENCODING=b:", "utf-8"), ("QUJD" * 20, "ascii")],
        [("NOTE:", "utf-8"), ("a€😀é" * 10, "utf-8")],
        [("NOTE;CHARSET=SHIFT_JIS:", "utf-8"), ("日本語のテキスト" * 3, "shift_jis")],
        [("X:", "utf-8"), ("😀😀", "utf-8"), ("abc" * 10, "ascii")],
    ],
)
@pytest.mark.parametrize("length", [75, 10, 4, 3, 2, 1])
def test_fold_bytes_matches_char_by_char(parts, length):
    """foldBytes() also folds as it always has, down to a lineLength of 1."""
    buf = _BoundedBytesIO()
    vobject.base.foldBytes(buf, parts, length)
    assert buf.getvalue() == _fold_bytes_char_by_char(parts, length)


class _CountingWrites:
    """Mixin counting write() calls."""

    writes = 0

    def write(self, s):
        self.writes += 1
        return super().write(s)  # pylint: disable=no-member


class _CountingStringIO(_CountingWrites, io.StringIO):
    pass


class _CountingBytesIO(_CountingWrites, io.BytesIO):
    pass


def test_fold_one_line_writes_whole_physical_lines():
    """
    #114: a long value is written a physical line at a time.

    It used to be written one character per write() call, which made
    serializing a 10 MB base64 ATTACH take about 3 seconds.
    """
    line = "ATTACH;ENCODING=BASE64;VALUE=BINARY:" + "QUJD" * 25_000
    buf = _CountingStringIO()
    vobject.base.foldOneLine(buf, line)

    folded = buf.getvalue()
    physical = folded.split("\r\n")[:-1]
    assert folded.replace("\r\n ", "") == line + "\r\n"
    assert all(len(part) <= 75 for part in physical)
    assert buf.writes <= 2 * len(physical) + 1


def test_fold_bytes_writes_whole_physical_lines():
    """The same for bytes output: an ASCII value is not written octet by octet."""
    header, value = "ATTACH;ENCODING=b:", "QUJD" * 25_000
    buf = _CountingBytesIO()
    vobject.base.foldBytes(buf, [(header, "utf-8"), (value, "ascii")])

    folded = buf.getvalue()
    physical = folded.split(b"\r\n")[:-1]
    assert folded.replace(b"\r\n ", b"") == (header + value).encode() + b"\r\n"
    assert all(len(part) <= 75 for part in physical)
    assert buf.writes <= 2 * len(physical) + 2
