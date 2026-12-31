#!/usr/bin/env python3
"""
Try vobject on other projects' calendar and vCard files, and compare versions.

    python tools/corpus.py fetch
    python tools/corpus.py run new.json
    uv run --no-project --with vobject==0.9.15 python tools/corpus.py run old.json
    python tools/corpus.py compare old.json new.json

``fetch`` copies the calendar and vCard files from the repositories in SOURCES,
each at a fixed commit, into ``corpus/`` at the top of this repository.  Git
ignores that directory: the files have various licences and may hold personal
data, so don't commit them.  You can put more files in ``corpus/local``, which
``fetch`` leaves alone.  To find who writes something, search ``corpus/``.

``run`` tries every file with whichever vobject the Python running it imports.
Each file gets one of these results, worst first:

    timeout      reading and writing took longer than --timeout
    not read     reading raised an exception, or found nothing
    not written  the file was read, but writing it raised an exception
    not reread   vobject can't read what it wrote
    unstable     reading and writing vobject's own output changes it again
    changed      the output has other lines than the file, ignoring their order
    same         the output has the same lines as the file

A failure isn't always a bug: many of these files are broken on purpose.
``compare`` is what matters: it shows the files whose result, output or error
differs between two runs, and exits with status 1 if there are any.
"""

import argparse
import collections
import concurrent.futures
import contextlib
import difflib
import json
import logging
import multiprocessing
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

CORPUS = Path(__file__).resolve().parent.parent / "corpus"
SUFFIXES = (".ics", ".ical", ".ifb", ".vcs", ".vcf", ".vcard")

# Directory name, GitHub repository, commit, and directories to leave out.  To
# update a commit, change it here, run fetch, and run both versions again.
SOURCES = (
    ("biweekly", "mangstadt/biweekly", "22c473c7788df978563e836a0bf07c723aa79331", ()),
    ("ez-vcard", "mangstadt/ez-vcard", "d42aebbfac76f813da1845ea90658072cfdb7b6e", ()),
    # The copies of the time zone database are generated, and all alike.
    (
        "ical4j",
        "ical4j/ical4j",
        "8b0e07e6a1e2b86a95305ff3663137b42c05cc91",
        ("src/main/resources/zoneinfo", "src/main/resources/zoneinfo-global"),
    ),
    ("ical4j-vcard", "ical4j/ical4j-vcard", "d7b82d7ec360c37dcafcafad7e1601c33409c4d3", ()),
    ("ical.js", "kewisch/ical.js", "e6b2e61930d819ff72a7e5b399d52c8b92131106", ()),
    ("ical.net", "ical-org/ical.net", "3c3c32cd1ea324871a95ae815b5d811dec4610da", ()),
    ("icalendar-python", "collective/icalendar", "9a39dfa7bd18038f79bd80f26b6bb447dede0585", ()),
    ("icalendar-ruby", "icalendar/icalendar", "0db4f2c431b37eedc217ddba5a2ad4b11ef34188", ()),
    ("khal", "pimutils/khal", "5a7aaa1fbc1822ec491976cbf73dac5df34dda28", ()),
    (
        "libical",
        "libical/libical",
        "f92bb9c9c5ba615e8c1bc18489cceb60abe684d4",
        ("zoneinfo", "test-data/zoneinfo2025c", "test-data/zoneinfo2025c-pure"),
    ),
    ("radicale", "Kozea/Radicale", "eefeb5e5cfc056c323f84cdddb3bd2b6be819fe4", ()),
    (
        "recurring-ical-events",
        "niccokunzmann/python-recurring-ical-events",
        "122bb847344698afd961c89462f936e0d0b0853e",
        (),
    ),
    ("sabre-vobject", "sabre-io/vobject", "52e12671b31ca7b796c324a036d01d9da07bbad7", ()),
)

# Worst first.
RESULTS = ("timeout", "not read", "not written", "not reread", "unstable", "changed", "same")


class Timeout(BaseException):
    """A file took too long.  Not an Exception, so that vobject can't catch it."""


# --- fetch


def _git(repo, *args, **kwargs):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, stdout=subprocess.PIPE, **kwargs).stdout


def _wanted(path, skip):
    """Return whether to copy the file at path, a string relative to its repository."""
    parts = PurePosixPath(path)
    if parts.is_absolute() or ".." in parts.parts or "\\" in path or parts.suffix.lower() not in SUFFIXES:
        return False
    return not any(PurePosixPath(directory) in parts.parents for directory in skip)


def fetch_source(url, commit, skip, target):
    """
    Replace the directory target with the wanted files of a repository.

    Git checks that what it receives is the commit asked for.  Nothing is
    checked out, so no links are followed and none of the repository's code runs.
    """
    with tempfile.TemporaryDirectory() as directory:
        repo = Path(directory)
        _git(repo, "init", "-q", "--bare")
        _git(repo, "fetch", "-q", "--depth", "1", url, commit)
        files = []
        for entry in _git(repo, "ls-tree", "-r", "-z", commit).split(b"\0")[:-1]:
            info, path = entry.split(b"\t", 1)
            mode, _, blob = info.decode().split()
            path = os.fsdecode(path)
            # 120000 is a symbolic link, and 160000 a submodule.
            if mode.startswith("100") and _wanted(path, skip):
                files.append((path, blob))
        data = _git(repo, "cat-file", "--batch", input="".join(blob + "\n" for _, blob in files).encode())

    if target.exists():
        shutil.rmtree(target)
    pos = 0
    for path, _ in files:
        end = data.index(b"\n", pos)
        size = int(data[pos:end].split()[2])
        out = target / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data[end + 1 : end + 1 + size])
        pos = end + 1 + size + 1
    return len(files)


def _fetch_one(source, force):
    """Fetch a source, unless it's already here at the right commit.  Return its error, if any."""
    name, repository, commit, skip = source
    target = CORPUS / name
    stamp = CORPUS / f".{name}"
    wanted = json.dumps([repository, commit, skip])
    if target.exists() and stamp.exists() and stamp.read_text(encoding="utf-8") == wanted and not force:
        print(f"{name}: up to date")
        return None
    stamp.unlink(missing_ok=True)
    try:
        count = fetch_source(f"https://github.com/{repository}", commit, skip, target)
    except (OSError, subprocess.CalledProcessError) as error:
        return f"{name}: failed: {error}"
    stamp.write_text(wanted, encoding="utf-8")
    print(f"{name}: {count} files")
    return None


def fetch(args):
    """Fetch every source, a few at a time."""
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        errors = [error for error in pool.map(lambda source: _fetch_one(source, args.force), SOURCES) if error]
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


# --- run


def _decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _lines(text):
    """Return the content lines of text, unfolded, with their names in upper case."""
    text = re.sub(r"\r\n|\r", "\n", text)
    lines = []
    for line in re.sub(r"\n[ \t]", "", text).split("\n"):
        if line.strip():
            name = re.match(r"[\w.-]*", line).group()
            lines.append(name.upper() + line[len(name) :])
    return lines


def _hide_generated(lines, original):
    """
    Replace what vobject makes up on each run, or for each version of itself.

    That's a UID, DTSTAMP or PRODID that isn't in the original file.
    """
    known = set(original)
    return [
        line if line in known else re.sub(r"^(UID|DTSTAMP|PRODID):.*", r"\1:(generated)", line, flags=re.DOTALL)
        for line in lines
    ]


def _message(error):
    # Object addresses differ on every run.
    return re.sub(r" at 0x[0-9a-fA-F]+", "", f"{type(error).__name__}: {error}")[:300]


def _try_file(data):
    """Return the result for a file's contents, with the output or error."""
    import vobject  # pylint: disable=import-outside-toplevel

    text = _decode(data)
    original = _lines(text)
    # 0.9 can't read bytes.
    old = vobject.VERSION.startswith("0.")

    def read(source):
        return list(vobject.readComponents(source))

    try:
        components = read(text if old else data)
        if not components:
            return {"result": "not read", "error": "no components found"}
    except Exception as error:  # pylint: disable=broad-exception-caught
        return {"result": "not read", "error": _message(error)}
    try:
        written = "".join(component.serialize() for component in components)
    except Exception as error:  # pylint: disable=broad-exception-caught
        return {"result": "not written", "error": _message(error)}

    output = _hide_generated(_lines(written), original)
    try:
        again = "".join(component.serialize() for component in read(written))
    except Exception as error:  # pylint: disable=broad-exception-caught
        return {"result": "not reread", "error": _message(error), "output": output}
    if _lines(again) != _lines(written):
        return {"result": "unstable", "output": output}
    same = collections.Counter(output) == collections.Counter(original)
    return {"result": "same" if same else "changed", "output": output}


def _worker(job):
    root, name, timeout = job

    def stop(signum, frame):
        raise Timeout

    logging.disable(logging.CRITICAL)
    data = (Path(root) / name).read_bytes()
    # Windows has no SIGALRM, so there a file can take for ever.
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, stop)
        signal.alarm(timeout)
    try:
        # Some versions print warnings.
        with open(os.devnull, "w", encoding="utf-8") as null, contextlib.redirect_stdout(null):
            with contextlib.redirect_stderr(null):
                entry = _try_file(data)
    except Timeout:
        entry = {"result": "timeout", "error": f"stopped after {timeout} s"}
    finally:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
    producer = re.search(r"^PRODID[^:\n]*:(.*)", "\n".join(_lines(_decode(data))), re.MULTILINE)
    entry["producer"] = producer.group(1).strip() if producer else None
    return name, entry


def run_files(root, timeout=60, jobs=None):
    """Return a dictionary of results for the files under root, by relative path."""
    names = sorted(
        path.relative_to(root).as_posix()
        for path in Path(root).rglob("*")
        if path.suffix.lower() in SUFFIXES and path.is_file()
    )
    # vobject remembers the time zones it has read, so each file needs a new
    # process.  Forking makes that cheap, where it's available.
    method = "fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn"
    with multiprocessing.get_context(method).Pool(jobs, maxtasksperchild=1) as pool:
        work = [(str(root), name, timeout) for name in names]
        return dict(sorted(pool.imap_unordered(_worker, work, chunksize=1)))


def run(args):
    """Try every file, print a summary, and save the results."""
    os.environ["TZ"] = "UTC"
    if hasattr(time, "tzset"):
        time.tzset()
    # Imported before the workers start, so that forked ones needn't.
    import dateutil  # pylint: disable=import-outside-toplevel

    import vobject  # pylint: disable=import-outside-toplevel

    about = {
        "vobject": vobject.VERSION,
        "path": os.path.dirname(os.path.abspath(vobject.__file__)),
        "python": platform.python_version(),
        "dateutil": dateutil.__version__,
    }
    print(_describe(about))
    files = run_files(args.corpus, args.timeout, args.jobs)
    if not files:
        print(f"No files in {args.corpus}: run fetch first", file=sys.stderr)
        return 2
    with open(args.output, "w", encoding="utf-8") as stream:
        json.dump({"about": about, "files": files}, stream, indent=1)

    counts = collections.Counter(entry["result"] for entry in files.values())
    for result in RESULTS:
        print(f"{counts[result]:6} {result}")
    if args.failures:
        for name, entry in files.items():
            if "error" in entry:
                print(f"\n{name} [{entry['producer']}]\n  {entry['result']}: {entry['error']}")
    return 0


# --- compare


def _describe(about):
    return "vobject {vobject} ({path}), Python {python}, dateutil {dateutil}".format(**about)


def compare_results(old, new, limit=10):
    """
    Return the differences between two dictionaries of results.

    The answer maps a kind of difference to a list of (file name, lines of
    detail).  At most limit lines of each file's output are shown.
    """
    found = {kind: [] for kind in ("worse", "better", "other output", "other error", "only in one run")}
    for name in sorted(set(old) | set(new)):
        if name not in old or name not in new:
            found["only in one run"].append((name, ["only in the " + ("new" if name in new else "old") + " run"]))
            continue
        before, after = old[name], new[name]
        detail = []
        if before["result"] != after["result"]:
            detail.append(f"{before['result']} -> {after['result']}")
        if before.get("error") != after.get("error"):
            detail += [f"{sign} {entry['error']}" for sign, entry in (("-", before), ("+", after)) if "error" in entry]
        if "output" in before and "output" in after:
            diff = difflib.unified_diff(before["output"], after["output"], lineterm="", n=0)
            lines = [line for line in list(diff)[2:] if not line.startswith("@@")]
            detail += [line[:200] for line in lines[:limit]]
            if len(lines) > limit:
                detail.append(f"... {len(lines) - limit} more lines")
        if not detail:
            continue
        rank = RESULTS.index(after["result"]) - RESULTS.index(before["result"])
        if rank:
            kind = "better" if rank > 0 else "worse"
        else:
            kind = "other output" if "output" in after and before["output"] != after["output"] else "other error"
        found[kind].append((name, detail))
    return found


def compare(args):
    """Print the differences between two saved runs."""
    runs = []
    for path in (args.old, args.new):
        with open(path, encoding="utf-8") as stream:
            runs.append(json.load(stream))
    print("old:", _describe(runs[0]["about"]))
    print("new:", _describe(runs[1]["about"]))
    found = compare_results(runs[0]["files"], runs[1]["files"], args.lines)
    for kind, files in found.items():
        if files and not args.summary:
            print(f"\n=== {kind}")
            for name, detail in files:
                print(name)
                for line in detail:
                    print("    " + line)
    print()
    for kind, files in found.items():
        print(f"{len(files):6} {kind}")
    return 1 if any(found.values()) else 0


def main(argv=None):
    """Run the command line."""
    # File names and contents may hold anything.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    parser = argparse.ArgumentParser(description="Try vobject on other projects' files, and compare versions.")
    commands = parser.add_subparsers(dest="command", required=True)

    sub = commands.add_parser("fetch", help="download the files")
    sub.add_argument("--force", action="store_true", help="fetch again what is already here")
    sub.set_defaults(func=fetch)

    sub = commands.add_parser("run", help="try every file with the installed vobject")
    sub.add_argument("output", help="where to save the results, as JSON")
    sub.add_argument("--corpus", type=Path, default=CORPUS, help="directory of files (default: %(default)s)")
    sub.add_argument("--timeout", type=int, default=60, help="seconds allowed for each file (default: %(default)s)")
    sub.add_argument("--jobs", type=int, help="files to try at once (default: one for each CPU)")
    sub.add_argument("--failures", action="store_true", help="also list the files with errors")
    sub.set_defaults(func=run)

    sub = commands.add_parser("compare", help="show the differences between two runs")
    sub.add_argument("old")
    sub.add_argument("new")
    sub.add_argument("--lines", type=int, default=10, help="lines of output to show per file (default: %(default)s)")
    sub.add_argument("--summary", action="store_true", help="show only the number of files")
    sub.set_defaults(func=compare)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
