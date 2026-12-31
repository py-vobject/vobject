"""The shared behaviour of the vobject subcommands: input, output, messages, exit status."""

import io
import logging
import sys

import pytest

import vobject
from vobject import cli
from vobject.cli import _common

EVENT = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\nBEGIN:VEVENT\r\nUID:1\r\n"
    "DTSTAMP:20260101T000000Z\r\nDTSTART:20260601T120000Z\r\n{extra}END:VEVENT\r\nEND:VCALENDAR\r\n"
)
# 12:00 UTC in Berlin.  (The TZID depends on the zone data: Europe/Berlin or CET.)
BERLIN = ":20260601T140000\r\n"


def _calendar(extra=""):
    return EVENT.format(extra=extra)


class _Stream:
    """Standard input, with its bytes in .buffer."""

    def __init__(self, data=b""):
        self.buffer = io.BytesIO(data)


@pytest.fixture(name="stdin")
def fixture_stdin(monkeypatch):
    """Set standard input's bytes."""

    def set_stdin(data):
        monkeypatch.setattr(sys, "stdin", _Stream(data.encode("utf-8")))

    return set_stdin


class _Output:
    """Standard output's bytes and standard error's text, from pytest's capsysbinary."""

    def __init__(self, capture):
        self.out, err = capture.readouterr()
        self.err = err.decode("utf-8")


@pytest.fixture(name="output")
def fixture_output(capsysbinary):
    """Call it to get what the command wrote so far (pytest replaces sys.stdout while a test runs)."""
    return lambda: _Output(capsysbinary)


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


# --------------------------------- vobject tz ---------------------------------


def test_tz_file_to_stdout(tmp_path, output):
    path = _write(tmp_path, "a.ics", _calendar())
    assert cli.main(["tz", "Europe/Berlin", path]) == 0
    assert BERLIN in output().out.decode()
    assert (tmp_path / "a.ics").read_bytes() == _calendar().encode()  # input untouched


def test_tz_stdin_to_stdout(stdin, output):
    stdin(_calendar())
    assert cli.main(["tz", "Europe/Berlin"]) == 0
    assert BERLIN in output().out.decode()


def test_tz_stdin_dash(stdin, output):
    stdin(_calendar())
    assert cli.main(["tz", "Europe/Berlin", "-"]) == 0
    assert BERLIN in output().out.decode()


def test_tz_output_file(tmp_path, output):
    path = _write(tmp_path, "a.ics", _calendar())
    out = tmp_path / "out.ics"
    assert cli.main(["tz", "Europe/Berlin", path, "-o", str(out)]) == 0
    assert BERLIN in out.read_bytes().decode()
    assert output().out == b""
    assert {p.name for p in tmp_path.iterdir()} == {"a.ics", "out.ics"}


def test_tz_in_place(tmp_path, output):
    first = _write(tmp_path, "a.ics", _calendar())
    second = _write(tmp_path, "b.ics", _calendar())
    assert cli.main(["tz", "Europe/Berlin", "--in-place", first, second]) == 0
    for name in ("a.ics", "b.ics"):
        assert BERLIN in (tmp_path / name).read_bytes().decode()
    assert output().out == b""
    assert {p.name for p in tmp_path.iterdir()} == {"a.ics", "b.ics"}  # no temporary files left


def test_tz_many_files_and_objects(tmp_path, output):
    first = _write(tmp_path, "a.ics", _calendar() + _calendar())
    second = _write(tmp_path, "b.ics", _calendar())
    assert cli.main(["tz", "Europe/Berlin", first, second]) == 0
    assert output().out.decode().count(BERLIN) == 3


def test_tz_in_place_needs_files(stdin, capsys):
    stdin(_calendar())
    with pytest.raises(SystemExit) as exc:
        cli.main(["tz", "Europe/Berlin", "--in-place"])
    assert exc.value.code == 2
    assert "--in-place needs files" in capsys.readouterr().err


def test_tz_unknown_zone(tmp_path, capsys):
    path = _write(tmp_path, "a.ics", _calendar())
    with pytest.raises(SystemExit) as exc:
        cli.main(["tz", "Europe/Berln", path])
    assert exc.value.code == 2
    assert "unknown time zone: Europe/Berln" in capsys.readouterr().err


def test_tz_zone_required(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["tz"])
    assert exc.value.code == 2
    assert "time zone to convert to is required" in capsys.readouterr().err


def test_tz_list(capsys):
    assert cli.main(["tz", "--list"]) == 0
    assert "Europe/Berlin" in capsys.readouterr().out.split()


def test_tz_missing_file(tmp_path, capsys):
    assert cli.main(["tz", "UTC", str(tmp_path / "missing.ics")]) == 2
    err = capsys.readouterr().err
    assert err.startswith("vobject tz: error: ") and "missing.ics" in err


def test_tz_unreadable_input(tmp_path, capsys):
    path = _write(tmp_path, "bad.ics", "BEGIN:VCALENDAR\r\nnot a line\r\n")
    assert cli.main(["tz", "UTC", path]) == 2
    assert "bad.ics" in capsys.readouterr().err


def test_tz_strict(tmp_path, output):
    # Lenient reading repairs an escaped URL; strict reading rejects it.
    path = _write(tmp_path, "a.ics", _calendar("URL:http://example.com/?a=1\\,2\r\n"))
    assert cli.main(["tz", "UTC", path]) == 0
    assert cli.main(["tz", "UTC", "--strict", path]) == 2
    assert "backslash" in output().err


def test_tz_failed_write_leaves_input(tmp_path, monkeypatch, capsys):
    path = _write(tmp_path, "a.ics", _calendar())

    def fail(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(_common.os, "replace", fail)
    assert cli.main(["tz", "Europe/Berlin", "--in-place", path]) == 2
    assert "No space left on device" in capsys.readouterr().err
    assert (tmp_path / "a.ics").read_bytes() == _calendar().encode()
    assert {p.name for p in tmp_path.iterdir()} == {"a.ics"}


# -------------------------------- vobject diff --------------------------------


def test_diff_same(tmp_path, output):
    first = _write(tmp_path, "a.ics", _calendar())
    second = _write(tmp_path, "b.ics", _calendar())
    assert cli.main(["diff", first, second]) == 0
    assert output().out == b""


def test_diff_different(tmp_path, capsys):
    first = _write(tmp_path, "a.ics", _calendar())
    second = _write(tmp_path, "b.ics", _calendar("SUMMARY:changed\r\n"))
    assert cli.main(["diff", first, second]) == 1
    assert "changed" in capsys.readouterr().out


def _events(*events):
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\n" + "".join(events) + "END:VCALENDAR\r\n"


def _event(uid, extra=""):
    return f"BEGIN:VEVENT\r\nUID:{uid}\r\nDTSTAMP:20260101T000000Z\r\n{extra}END:VEVENT\r\n"


ALARM = "BEGIN:VALARM\r\nACTION:DISPLAY\r\nDESCRIPTION:reminder\r\nTRIGGER:-PT5M\r\nEND:VALARM\r\n"


@pytest.mark.parametrize(
    "left,right,added",
    [
        (_events(_event("a")), _events(_event("a"), _event("b")), "+   UID: b"),
        (_events(), _events(_event("a")), "+   UID: a"),
        (_events(_event("a")), _events(_event("a", ALARM)), "+ VALARM"),
        (_events(_event("a", ALARM)), _events(_event("a", ALARM + ALARM)), "+ VALARM"),
    ],
    ids=["event-sorting-last", "first-file-empty", "first-alarm", "second-alarm"],
)
def test_diff_only_in_second_file(tmp_path, capsys, left, right, added):
    first = _write(tmp_path, "a.ics", left)
    second = _write(tmp_path, "b.ics", right)
    assert cli.main(["diff", first, second]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert added in lines
    assert not [line for line in lines if line.startswith("-")]


def test_diff_stdin(tmp_path, stdin):
    first = _write(tmp_path, "a.ics", _calendar())
    stdin(_calendar())
    assert cli.main(["diff", first, "-"]) == 0


def test_diff_both_stdin(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["diff", "-", "-"])
    assert exc.value.code == 2
    assert "only one file can be standard input" in capsys.readouterr().err


def test_diff_error(tmp_path, capsys):
    first = _write(tmp_path, "a.ics", _calendar())
    assert cli.main(["diff", first, str(tmp_path / "missing.ics")]) == 2
    assert "vobject diff: error: " in capsys.readouterr().err


def test_diff_empty_file(tmp_path, capsys):
    first = _write(tmp_path, "a.ics", _calendar())
    empty = _write(tmp_path, "empty.ics", "")
    assert cli.main(["diff", first, empty]) == 2
    assert "no iCalendar or vCard object found" in capsys.readouterr().err


# ------------------------------ vobject anonymize -----------------------------


def test_anonymize_missing_file(tmp_path, capsys):
    assert cli.main(["anonymize", str(tmp_path / "missing.vcf")]) == 2
    assert "vobject anonymize: error: " in capsys.readouterr().err


def test_anonymize_quiet_short_option(tmp_path, output):
    path = _write(tmp_path, "a.vcf", "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Jane\r\nN:Doe;Jane;;;\r\nEND:VCARD\r\n")
    assert cli.main(["anonymize", "-q", "--seed", "1", path]) == 0
    result = output()
    assert b"Jane" not in result.out
    assert result.err == ""


# -------------------------------- shared parts --------------------------------


def test_messages_restore_vobject_loggers():
    base = logging.getLogger("vobject.base")
    before = (base.level, base.handlers[:], base.propagate)
    with _common.messages("vobject test", verbose=True):
        assert base.level == logging.NOTSET
    assert (base.level, base.handlers, base.propagate) == before


def test_warnings_go_to_stderr(tmp_path, output):
    # Invalid base64 is kept as read, with a warning from vobject.
    path = _write(tmp_path, "a.ics", _calendar("ATTACH;ENCODING=BASE64;VALUE=BINARY:AAECA\r\n"))
    assert cli.main(["tz", "UTC", path]) == 0
    assert "vobject tz: WARNING: ATTACH at line" in output().err
    assert cli.main(["tz", "UTC", "-q", path]) == 0
    assert output().err == ""


def test_verbose(tmp_path, output):
    path = _write(tmp_path, "a.ics", _calendar())
    assert cli.main(["tz", "UTC", "-v", path]) == 0
    assert f"converting {path}" in output().err


def test_interrupted(monkeypatch, capsys):
    def interrupt():
        raise KeyboardInterrupt

    assert _common.run("vobject test", interrupt) == 130
    assert "interrupted" in capsys.readouterr().err


def test_old_commands_unchanged(tmp_path, monkeypatch):
    """change_tz still writes FILE.converted; ics_diff still exits 0 when files differ."""
    path = _write(tmp_path, "a.ics", _calendar())
    monkeypatch.setattr(sys, "argv", ["change_tz", path, "Europe/Berlin"])
    cli.change_tz()
    assert BERLIN in (tmp_path / "a.ics.converted").read_bytes().decode()
    other = _write(tmp_path, "b.ics", _calendar("SUMMARY:changed\r\n"))
    monkeypatch.setattr(sys, "argv", ["ics_diff", path, other])
    assert cli.ics_diff() is None


def test_vobject_still_importable_after_commands():
    assert vobject.readOne(_calendar()).vevent.uid.value == "1"
