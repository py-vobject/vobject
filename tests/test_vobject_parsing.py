import datetime
import io
import time

import pytest

import vobject

silly_test_text = (
    "sillyname:name\r\n"
    "profile:sillyprofile\r\n"
    "stuff:folded\r\n"
    " line\r\n"
    "morestuff;asinine:this line is not folded, but in practice probably ought to be, as it is exceptionally long, "
    "and moreover demonstratively stupid\r\n"
)

standard_test_text = (
    "BEGIN:VCALENDAR\r\n"
    "CALSCALE:GREGORIAN\r\n"
    "X-WR-TIMEZONE;VALUE=TEXT:US/Pacific\r\n"
    "METHOD:PUBLISH\r\n"
    "PRODID:-//Apple Computer\\, Inc//iCal 1.0//EN\r\n"
    "X-WR-CALNAME;VALUE=TEXT:Example\r\n"
    "VERSION:2.0\r\n"
    "BEGIN:VEVENT\r\n"
    "SEQUENCE:5\r\n"
    "DTSTART;TZID=US/Pacific:20021028T140000\r\n"
    "RRULE:FREQ=Weekly;COUNT=10\r\n"
    "DTSTAMP:20021028T011706Z\r\n"
    "SUMMARY:Coffee with Jason\r\n"
    "UID:EC9439B1-FF65-11D6-9973-003065F99D04\r\n"
    "DTEND;TZID=US/Pacific:20021028T150000\r\n"
    "BEGIN:VALARM\r\n"
    "TRIGGER;VALUE=DURATION:-P1D\r\n"
    "ACTION:DISPLAY\r\n"
    "DESCRIPTION:Event reminder\\, with comma\\nand line feed\r\n"
    "END:VALARM\r\n"
    "END:VEVENT\r\n"
    "BEGIN:VTIMEZONE\r\n"
    "X-LIC-LOCATION:Random location\r\n"
    "TZID:US/Pacific\r\n"
    "LAST-MODIFIED:19870101T000000Z\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:19671029T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10\r\n"
    "TZOFFSETFROM:-0700\r\n"
    "TZOFFSETTO:-0800\r\n"
    "TZNAME:PST\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:19870405T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=4\r\n"
    "TZOFFSETFROM:-0800\r\n"
    "TZOFFSETTO:-0700\r\n"
    "TZNAME:PDT\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
    "END:VCALENDAR\r\n"
)

bad_stream = (
    "BEGIN:VCALENDAR\r\n"
    "CALSCALE:GREGORIAN\r\n"
    "X-WR-TIMEZONE;VALUE=TEXT:US/Pacific\r\n"
    "METHOD:PUBLISH\r\n"
    "PRODID:-//Apple Computer\\, Inc//iCal 1.0//EN\r\n"
    "X-WR-CALNAME;VALUE=TEXT:Example\r\n"
    "VERSION:2.0\r\n"
    "BEGIN:VEVENT\r\n"
    "DTSTART:20021028T140000Z\r\n"
    "BEGIN:VALARM\r\n"
    "TRIGGER:a20021028120000\r\n"
    "ACTION:DISPLAY\r\n"
    "DESCRIPTION:This trigger has a nonsensical value\r\n"
    "END:VALARM\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)

bad_line = (
    "BEGIN:VCALENDAR\r\n"
    "METHOD:PUBLISH\r\n"
    "VERSION:2.0\r\n"
    "BEGIN:VEVENT\r\n"
    "DTSTART:19870405T020000\r\n"
    "X-BAD/SLASH:TRUE\r\n"
    "X-BAD_UNDERSCORE:TRUE\r\n"
    "UID:EC9439B1-FF65-11D6-9973-003065F99D04\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)

quoted_printable = (
    "BEGIN:VCARD\r\n"
    "VERSION:2.1\r\n"
    "N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=E9=BB=84;=E4=B8=96=E5=8B=87;;;\r\n"
    "FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=E9=BB=84=E4=B8=96=E5=8B=87\r\n"
    "TEL;CELL:15810139237\r\n"
    "TEL;WORK:01088520374\r\n"
    "ADR;HOME;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:;;;=E5=8C=97=E4=BA=AC=20=E4=B8=B0=E5=8F=B0=E5=8C=BA;;;\r\n"
    "URL;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=68=74=74=70=3A=2F=2F=77=65=69=62=6F=2E=63=6F=6D=2F=33=30=39=34=39=30="
    "\r\n"
    "=30=34=33=33=3F=E9=97=AA=E9=97=AA=48=E7=BA=A2=E6=98=9F\r\n"
    "END:VCARD\r\n"
)


def test_readOne():
    """
    Test reading first component of ics
    """
    cal = silly_test_text
    silly = vobject.base.readOne(cal)
    assert (
        str(silly)
        == "<SILLYPROFILE| [<MORESTUFF{}['asinine']this line is not folded, but in practice probably ought to be, as it is "
        "exceptionally long, and moreover demonstratively stupid>, <SILLYNAME{}[]name>, <STUFF{}[]foldedline>]>"
    )
    assert str(silly.stuff) == "<STUFF{}[]foldedline>"


def test_importing():
    """
    Test importing ics
    """
    cal = standard_test_text
    c = vobject.base.readOne(cal, validate=True)
    assert str(c.vevent.valarm.trigger) == "<TRIGGER{}[]-1 day, 0:00:00>"
    assert str(c.vevent.dtstart.value) == "2002-10-28 14:00:00-08:00"
    assert isinstance(c.vevent.dtstart.value, datetime.datetime)
    assert str(c.vevent.dtend.value) == "2002-10-28 15:00:00-08:00"
    assert isinstance(c.vevent.dtend.value, datetime.datetime)
    assert c.vevent.dtstamp.value == datetime.datetime(2002, 10, 28, 1, 17, 6, tzinfo=datetime.timezone.utc)

    vevent = c.vevent.transformFromNative()
    assert str(vevent.rrule) == "<RRULE{}[]FREQ=Weekly;COUNT=10>"


def test_bad_stream():
    """
    Test bad ics stream
    """
    with pytest.raises(vobject.base.ParseError):
        vobject.base.readOne(bad_stream)


def test_empty_stream():
    """
    An empty or whitespace-only stream has no components and used to raise a
    bare StopIteration; it should raise ParseError.
    """
    for stream in ("", "   ", "\n\n\t"):
        with pytest.raises(vobject.base.ParseError):
            vobject.base.readOne(stream)


def test_bad_line():
    """
    Test bad line in ics file
    """
    with pytest.raises(vobject.base.ParseError):
        vobject.base.readOne(bad_line)

    cal = vobject.base.readOne(bad_line, ignoreUnreadable=True)
    assert str(cal.vevent.x_bad_underscore) == "<X-BAD-UNDERSCORE{}[]TRUE>"


def test_skipped_line_text_is_only_logged_at_debug(caplog):
    """
    The text of a line that can't be parsed may be personal data.
    """
    text = "Jane Doe, 1 Secret Street " + "x" * 500
    card = f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Jane\r\n{text}\r\nEND:VCARD\r\n"

    with caplog.at_level("DEBUG", logger="vobject.base"):
        assert vobject.readOne(card, ignoreUnreadable=True).fn.value == "Jane"

    skipped = [r for r in caplog.records if r.getMessage().startswith("Skipped line 4")]
    assert [r.levelname for r in skipped] == ["ERROR", "DEBUG"]
    assert "Jane Doe" not in skipped[0].getMessage()
    assert "Jane Doe" in skipped[1].getMessage()
    assert len(skipped[1].getMessage()) < 200

    # the exception still has the whole text
    with pytest.raises(vobject.base.ParseError) as error:
        vobject.readOne(card)
    assert text in str(error.value)


def test_parsing_folded_value():
    """
    Test a folded logical line, using vObject folding (a leading space).
    """
    raw = "BEGIN:XXX\r\n" + "PROPERTY:start\r\n" + "  middle \r\n" + " end\r\n" + "END:XXX\r\n"
    obj = vobject.readOne(raw)
    assert obj.contents["property"][0].value == "start middle end"


def test_parsing_folded_value_with_blank_line():
    """
    Test a folded logical line, with an empty link save for the folding space.
    """
    raw = (
        "BEGIN:XXX\r\n"
        + "PROPERTY:start\r\n"
        + "  pre-blank X\r\n"
        + " \r\n"
        + " X post-blank\r\n"
        + "  end\r\n"
        + "END:XXX\r\n"
    )
    obj = vobject.readOne(raw)
    assert obj.contents["property"][0].value == "start pre-blank XX post-blank end"


def test_parse_params():
    """
    Test parsing parameters
    """
    assert vobject.base.parseParams(';ALTREP="http://www.wiz.org"') == [["ALTREP", "http://www.wiz.org"]]
    assert vobject.base.parseParams(';ALTREP="http://www.wiz.org;;",Blah,Foo;NEXT=Nope;BAR') == [
        ["ALTREP", "http://www.wiz.org;;", "Blah", "Foo"],
        ["NEXT", "Nope"],
        ["BAR"],
    ]


def test_quoted_printable():
    """
    The use of QUOTED-PRINTABLE encoding
    """
    vobjs = vobject.base.readComponents(quoted_printable, allowQP=True)
    for vo in vobjs:
        assert vo is not None


def test_parsing_quopri_folded_value():
    """
    Test parsing of QUOTED-PRINTABLE folded logical lines.
    """
    raw = (
        "PROP1;PAR1;PAR2=PV:plain text\r\n"
        + "PROP2;PAR1;ENCODING=QUOTED-PRINTABLE:start =\r\n"
        + "middle=\r\n"
        + " end\r\n"
        + "PROP3;QUOTED-PRINTABLE:embedded newline >=0C=0A<\r\n"
        + "PROP4:plain text\r\n"
    )

    fp = io.StringIO(raw)
    lines = list(vobject.base.getLogicalLines(fp, allowQP=True))
    assert len(lines) == 4
    assert lines[0][0] == "PROP1;PAR1;PAR2=PV:plain text"
    assert lines[0][1] == 1
    assert lines[1][0] == "PROP2;PAR1;ENCODING=QUOTED-PRINTABLE:start middle end"
    assert lines[1][1] == 2
    assert lines[2][0] == "PROP3;QUOTED-PRINTABLE:embedded newline >=0C=0A<"
    assert lines[2][1] == 5
    assert lines[3][0] == "PROP4:plain text"
    assert lines[3][1] == 6


def test_missing_object_terminator():
    """
    Test parsing of vObject without line terminator on final line.
    """
    # Proper CRLF.
    raw = "BEGIN:VCARD\r\n" + "END:VCARD"
    card = vobject.readOne(raw)
    assert card is not None

    # Check with folded line too.
    raw = "BEGIN:VCARD\r\n" + "END:\r\n" + " VCARD"
    card = vobject.readOne(raw)
    assert card is not None

    # LF-only (Unix-style).
    raw = "BEGIN:VCARD\n" + "END:VCARD"
    card = vobject.readOne(raw)
    assert card is not None

    # CR-only (old MacOS-style).
    raw = "BEGIN:VCARD\r" + "END:VCARD"
    card = vobject.readOne(raw)
    assert card is not None


def test_parsing_error_line_number():
    """
    Check that the line number reported for a parsing error is correct.
    """
    # Mismatched item names, with folded line.
    raw = "BEGIN:\r\n" + " AAA\r\n" + "END:BBB"
    with pytest.raises(vobject.base.ParseError) as e:
        vobject.readOne(raw)

    # Check line number of parsing error.
    assert e.value.lineNumber == 3


def test_parsing_quopri_marker_split_by_folding():
    """
    A QUOTED-PRINTABLE marker split across vObject-folded lines is still
    recognised, so the following soft line break is joined.
    """
    raw = "PROP;ENCODING=QUOTED-PRIN\r\n TABLE:start =\r\nend\r\nPROP2:x\r\n"

    lines = list(vobject.base.getLogicalLines(io.StringIO(raw), allowQP=True))
    assert [line for line, _ in lines] == ["PROP;ENCODING=QUOTED-PRINTABLE:start end", "PROP2:x"]


def test_parsing_quopri_many_folded_lines_is_linear():
    """
    Joining N quoted-printable soft line breaks takes time linear in N.

    It used to copy and lower-case the whole accumulated value for every
    physical line, which took about 5 s for 100,000 folded lines (and four
    times as long for each doubling); it now takes well under 0.1 s.
    """
    count = 100_000
    raw = "NOTE;ENCODING=QUOTED-PRINTABLE:a=\r\n" + "b=\r\n" * count + "c\r\n"

    start = time.perf_counter()
    lines = list(vobject.base.getLogicalLines(io.StringIO(raw), allowQP=True))
    elapsed = time.perf_counter() - start

    assert lines == [("NOTE;ENCODING=QUOTED-PRINTABLE:a" + "b" * count + "c", 1)]
    assert elapsed < 2.0


def test_parsing_quopri_whitespace_only_first_line():
    """
    Input whose first line is only whitespace doesn't raise IndexError.
    The whitespace is kept as a line, as the default reader always has.
    """
    for allow_qp in (True, False):
        assert list(vobject.base.getLogicalLines(io.StringIO(" "), allowQP=allow_qp)) == [(" ", 1)]


def _logical(raw, **kwargs):
    return [line for line, _ in vobject.base.getLogicalLines(io.StringIO(raw), **kwargs)]


def test_quoted_printable_soft_breaks_by_default():
    """
    A vCard 2.1 quoted-printable value continued with soft line breaks is
    read by the default readOne(), without allowQP=True (#70).
    """
    card = vobject.readOne(
        "BEGIN:VCARD\r\nVERSION:2.1\r\nFN:x\r\nN:x;;;;\r\n"
        "NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:line one=0D=0A=\r\n"
        "line two, Caf=C3=A9=\r\n"
        " and more\r\n"
        "END:VCARD\r\n"
    )
    assert card.note.value == "line one\r\nline two, Café and more"


@pytest.mark.parametrize(
    "header",
    [
        "NOTE;ENCODING=QUOTED-PRINTABLE:",
        "NOTE;encoding=quoted-printable:",
        "NOTE;QUOTED-PRINTABLE:",
        "NOTE;quoted-printable:",
        "NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:",
        "NOTE;ENCODING=QUOTED-PRINTABLE;CHARSET=UTF-8:",
        "NOTE;ENCODING=8BIT,QUOTED-PRINTABLE:",
        'NOTE;ENCODING="QUOTED-PRINTABLE":',
        'X-T;X-L="a:b;c";QUOTED-PRINTABLE:',
        "item1.NOTE;QUOTED-PRINTABLE:",
    ],
)
def test_quoted_printable_header_forms(header):
    assert _logical(header + "a=\r\nb\r\nNEXT:x\r\n") == [header + "ab", "NEXT:x"]


@pytest.mark.parametrize(
    "line",
    [
        "NOTE:mentions quoted-printable=",
        "X-FOO;X-P=quoted-printable:a=",
        "X-FOO;X-QUOTED-PRINTABLE=1:a=",
        "NOTE;ENCODING=BASE64:aGk=",
        "quoted-printable=",
    ],
)
def test_soft_break_only_when_header_declares_quoted_printable(line):
    """A trailing "=" only joins the next line when the header declares QP."""
    assert _logical(line + "\r\nNEXT:x\r\n") == [line, "NEXT:x"]


@pytest.mark.parametrize("trailing", [" ", "\t", "  \t "])
def test_soft_break_with_trailing_whitespace(trailing):
    """RFC 2045: whitespace added after a soft break's "=" is ignored."""
    assert _logical(f"NOTE;QUOTED-PRINTABLE:a={trailing}\r\nb\r\n") == ["NOTE;QUOTED-PRINTABLE:ab"]


def test_space_after_soft_break_is_data():
    """After a soft break, a leading space belongs to the value."""
    assert _logical("NOTE;QUOTED-PRINTABLE:a=\r\n b\r\n") == ["NOTE;QUOTED-PRINTABLE:a b"]


@pytest.mark.parametrize("allow_qp", [True, False])
def test_allow_qp_ignored(allow_qp):
    raw = "NOTE;QUOTED-PRINTABLE:a=\r\nb\r\nX:1\r\n fold\r\n"
    assert _logical(raw, allowQP=allow_qp) == ["NOTE;QUOTED-PRINTABLE:ab", "X:1fold"]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("A:1\r\nB:2\r\n\r\nC:3\r\n", [("A:1", 1), ("B:2", 2), ("C:3", 4)]),
        ("A:1\rB:2\r C\rD:4\n", [("A:1", 1), ("B:2C", 2), ("D:4", 4)]),
        ("A:1\nB:2\n\n\nC:3", [("A:1", 1), ("B:2", 2), ("C:3", 5)]),
    ],
)
def test_line_ends_and_numbers(raw, expected):
    """CRLF, CR and LF line ends; line numbers count blank lines."""
    assert list(vobject.base.getLogicalLines(io.StringIO(raw))) == expected


def test_quoted_printable_written_and_read_back_by_default():
    """vobject's own QP output, with soft breaks, reads back with readOne()."""
    card = vobject.vCard(version="2.1")
    card.add("fn").value = "x"
    card.add("n").value = vobject.vcard.Name(family="x")
    card.add("note").value = "Café\n" + "long text " * 20
    text = card.serialize()
    assert "QUOTED-PRINTABLE" in text and "=\r\n" in text
    assert vobject.readOne(text).note.value == "Café\n" + "long text " * 20


def test_empty_param_value_preserved_not_singleton():
    """Explicit empty parameter value (e.g. CN=) stays in params and serializes with '='."""
    assert vobject.base.parseParams(";CN=;PARTSTAT=NEEDS-ACTION") == [["CN", ""], ["PARTSTAT", "NEEDS-ACTION"]]
    assert vobject.base.parseParams(";WORK;CN=") == [["WORK"], ["CN", ""]]

    ics = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:empty-cn-test\r\n"
        "ATTENDEE;CN=;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:user@example.com\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    cal = vobject.readOne(ics)
    att = cal.vevent.attendee
    assert att.singletonparams == []
    assert att.params["CN"] == [""]
    serialized = cal.serialize()
    assert ";CN;" not in serialized
    assert "ATTENDEE;CN=;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:user@example.com" in serialized


# --- #149: the parameter pattern must fail fast on malformed lines ---------


SLOW_LINES = [
    "X" + ";A=b,c" * 40 + ";:v",  # a trailing empty parameter
    "X" + ";A=b,c" * 40 + "=;:v",
    "X;A" + "=" * 2000 + ";:v",
    "X;A" + "=," * 2000 + ";:v",
]


def test_malformed_parameters_fail_fast():
    """
    A malformed parameter list used to take exponential time to reject: an
    88-byte line took over five seconds (#149).  Run in a subprocess, so a
    regression fails the test rather than hanging it.
    """
    import subprocess
    import sys

    code = (
        "import vobject\n"
        f"lines = {SLOW_LINES!r}\n"
        "for line in lines:\n"
        "    try:\n"
        "        vobject.base.parseLine(line)\n"
        "    except vobject.base.ParseError:\n"
        "        pass\n"
        "    card = 'BEGIN:VCARD\\r\\nVERSION:3.0\\r\\nFN:x\\r\\nN:x;;;;\\r\\n' + line + '\\r\\nEND:VCARD\\r\\n'\n"
        "    try:\n"
        "        vobject.readOne(card)\n"
        "    except vobject.base.ParseError:\n"
        "        pass\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True, timeout=30)


@pytest.mark.parametrize(
    "line,parsed",
    [
        ("TEL;TYPE=WORK,VOICE:1", ("TEL", [["TYPE", "WORK", "VOICE"]], "1", None)),
        ("X;A=b=c:v", ("X", [["A", "b=c"]], "v", None)),  # "=" inside an unquoted value
        ('X;A="q:x",y:v', ("X", [["A", "q:x", "y"]], "v", None)),
        ('X;TYPE,c="q:;,":v', ("X", [["TYPE"]], "v", None)),
        ("item1.ADR;TYPE=home;PREF:;;a;b;c;d;e", ("ADR", [["TYPE", "home"], ["PREF"]], ";;a;b;c;d;e", "item1")),
        ("X;A=;B=,:v", ("X", [["A", ""], ["B", ""]], "v", None)),
    ],
)
def test_parameter_lines_parse_as_before(line, parsed):
    """The faster pattern accepts exactly the lines the old one did (#149)."""
    assert vobject.base.parseLine(line) == parsed
