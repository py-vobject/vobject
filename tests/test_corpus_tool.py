"""tools/corpus.py: copying files from a repository, trying them, and comparing runs."""

import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

# Imported by name, so that the processes it starts can import it too.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
corpus = importlib.import_module("corpus")


def _event(*lines):
    lines = ("BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:me", "BEGIN:VEVENT", *lines, "END:VEVENT", "END:VCALENDAR")
    return "".join(line + "\r\n" for line in lines).encode()


COMPLETE = ("UID:1", "DTSTART:20270101T100000Z", "DTSTAMP:20270101T000000Z")


@pytest.mark.parametrize(
    "path, wanted",
    [
        ("a/b.ics", True),
        ("a/B.VCF", True),
        ("a/b.txt", False),
        ("skip/this/b.ics", False),
        ("skip/this-not/b.ics", True),
        ("../b.ics", False),
        ("/b.ics", False),
        ("a\\..\\b.ics", False),
    ],
)
def test_wanted(path, wanted):
    """Only calendar and vCard files are copied, and never to outside the target."""
    # pylint: disable-next=protected-access
    assert corpus._wanted(path, ("skip/this",)) is wanted


def test_fetch_source(tmp_path):
    """The wanted files are copied byte for byte, and older ones removed."""
    repo = tmp_path / "repo"
    (repo / "zones").mkdir(parents=True)
    contents = {"one.ics": b"a\r\nb\n\0", "two.vcf": b"", "zones/three.ics": b"c", "readme.txt": b"d"}
    for name, data in contents.items():
        (repo / name).write_bytes(data)

    def git(*args):
        settings = ("-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "core.autocrlf=false")
        settings += ("-c", "commit.gpgsign=false")
        return subprocess.run(["git", "-C", str(repo), *settings, *args], check=True, stdout=subprocess.PIPE).stdout

    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "x")
    target = tmp_path / "target"
    target.mkdir()
    (target / "old.ics").write_bytes(b"old")

    assert corpus.fetch_source(str(repo), git("rev-parse", "HEAD").decode().strip(), ("zones",), target) == 2
    assert {path.name: path.read_bytes() for path in target.iterdir()} == {"one.ics": b"a\r\nb\n\0", "two.vcf": b""}


def test_run_and_compare(tmp_path, capsys):
    """Each file gets a result, and two runs of the same version don't differ."""
    files = tmp_path / "files"
    files.mkdir()
    (files / "same.ics").write_bytes(_event(*COMPLETE))
    (files / "folded.ics").write_bytes(_event(*COMPLETE, "SUMMARY:a\r\n b"))
    # vobject makes up the DTSTAMP and UID, differently on each run.
    (files / "changed.ics").write_bytes(_event("DTSTART:20270101T100000Z"))
    (files / "unwritable.ics").write_bytes(_event(*COMPLETE, "UID:2"))
    (files / "unreadable.ics").write_bytes(_event(*COMPLETE, "nonsense"))
    (files / "empty.ics").write_bytes(b"")
    (files / "ignored.txt").write_bytes(b"")
    runs = [str(tmp_path / "1.json"), str(tmp_path / "2.json")]
    for run in runs:
        assert corpus.main(["run", run, "--corpus", str(files), "--jobs", "2"]) == 0

    results = json.loads(Path(runs[0]).read_text(encoding="utf-8"))["files"]
    assert {name: entry["result"] for name, entry in results.items()} == {
        "same.ics": "same",
        "folded.ics": "same",
        "changed.ics": "changed",
        "unwritable.ics": "not written",
        "unreadable.ics": "not read",
        "empty.ics": "not read",
    }
    assert results["same.ics"]["producer"] == "me"
    assert corpus.main(["compare", *runs]) == 0

    results["same.ics"] = {"result": "not read", "error": "oops"}
    Path(runs[1]).write_text(json.dumps({"about": _about(), "files": results}), encoding="utf-8")
    capsys.readouterr()
    assert corpus.main(["compare", *runs]) == 1
    assert "=== worse\nsame.ics\n    same -> not read\n    + oops\n" in capsys.readouterr().out


def _about():
    return dict.fromkeys(("vobject", "path", "python", "dateutil"), "x")


def test_compare_results():
    """Differences are sorted by kind, and long ones cut short."""
    old = {
        "better": {"result": "not read", "error": "x"},
        "output": {"result": "changed", "output": ["A:1", "B:1", "C:1"]},
        "error": {"result": "not read", "error": "x"},
        "gone": {"result": "same", "output": []},
        "equal": {"result": "same", "output": []},
    }
    new = {
        "better": {"result": "same", "output": []},
        "output": {"result": "changed", "output": ["A:2", "B:1", "C:1"]},
        "error": {"result": "not read", "error": "y"},
        "equal": {"result": "same", "output": []},
    }
    assert corpus.compare_results(old, new, limit=1) == {
        "worse": [],
        "better": [("better", ["not read -> same", "- x"])],
        "other output": [("output", ["-A:1", "... 1 more lines"])],
        "other error": [("error", ["- x", "+ y"])],
        "only in one run": [("gone", ["only in the old run"])],
    }


def test_run_without_files(tmp_path):
    """An empty corpus is an error, not a clean run."""
    assert corpus.main(["run", str(tmp_path / "out.json"), "--corpus", str(tmp_path)]) == 2
