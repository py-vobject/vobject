"""
What every ``vobject`` subcommand shares: input, output, messages, exit status.

- Input: files, or standard input for ``-`` (and when no file is given).
  Each input can hold many objects (``read_objects()``).
- Output: standard output, ``-o FILE``, or ``--in-place``.  Files are written
  atomically: to a temporary file in the same directory, then renamed, so a
  failure never leaves a half-written file.
- Messages: errors, warnings and progress go to standard error, prefixed
  with the command's name.  Quiet by default: ``-v`` adds progress, ``-q``
  hides warnings (vobject's own included).
- ``--strict`` reads with ``validate=True``.
- Exit status: 0 on success, 2 for an error (``CommandError``, a file that
  can't be read or parsed, or bad arguments), 130 for Ctrl-C.  A command
  may return its own status (``vobject diff`` returns 1 for "different").
"""

import contextlib
import logging
import os
import sys
import tempfile

import vobject

EXIT_OK = 0
EXIT_ERROR = 2
EXIT_INTERRUPTED = 130


class CommandError(Exception):
    """An error to report on standard error; the command exits with status 2."""


def add_input_arguments(parser, many=True):
    """Add the input file argument(s), and ``--strict``."""
    if many:
        parser.add_argument("files", nargs="*", metavar="FILE", help="input files ('-' or none: standard input)")
    parser.add_argument(
        "--strict", action="store_true", help="read strictly (validate=True): reject what would otherwise be repaired"
    )


def add_output_arguments(parser, in_place=True):
    """Add ``-o``/``--output`` and, if in_place, ``--in-place``."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-o", "--output", metavar="FILE", help="write to FILE (default: standard output)")
    if in_place:
        group.add_argument("--in-place", action="store_true", help="replace each input file with its result")


def add_message_arguments(parser):
    """Add ``-v``/``--verbose`` and ``-q``/``--quiet``."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-v", "--verbose", action="store_true", help="report progress on standard error")
    group.add_argument("-q", "--quiet", action="store_true", help="don't report warnings, only errors")


def read_input(path):
    """The bytes of a file, or of standard input for ``-``."""
    if path == "-":
        return sys.stdin.buffer.read()
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        raise CommandError(f"{path}: {e.strerror}") from e


def input_name(path):
    return "<stdin>" if path == "-" else path


def read_objects(path, strict=False):
    """Every top-level object in a file (or standard input for ``-``), as a list."""
    data = read_input(path)
    try:
        return list(vobject.readComponents(data, validate=strict))
    except vobject.base.VObjectError as e:
        raise CommandError(f"{input_name(path)}: {e}") from e


def read_one(path, strict=False):
    """The single object in a file; an error if it holds none."""
    objects = read_objects(path, strict)
    if not objects:
        raise CommandError(f"{input_name(path)}: no iCalendar or vCard object found")
    return objects[0]


def serialize(objects):
    """The objects written out, as bytes."""
    try:
        return b"".join(obj.serialize().encode("utf-8") for obj in objects)
    except vobject.base.VObjectError as e:
        raise CommandError(f"can't write the result: {e}") from e


def write_file(path, data):
    """Write bytes to path atomically (a temporary file, then a rename)."""
    directory = os.path.dirname(os.path.abspath(path))
    try:
        fd, temp = tempfile.mkstemp(dir=directory, prefix=".vobject-", suffix=".tmp")
    except OSError as e:
        raise CommandError(f"{path}: {e.strerror}") from e
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if os.path.exists(path):
            os.chmod(temp, os.stat(path).st_mode & 0o7777)
        os.replace(temp, path)
    except OSError as e:
        with contextlib.suppress(OSError):
            os.unlink(temp)
        raise CommandError(f"{path}: {e.strerror}") from e


def write_output(data, output=None):
    """Write bytes to the output file, or to standard output."""
    if output and output != "-":
        write_file(output, data)
    else:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()


@contextlib.contextmanager
def messages(prog, verbose=False, quiet=False):
    """
    Send vobject's log messages, and the command's, to standard error.

    Yields a logger for the command.  vobject's loggers are restored
    afterwards, so running a command from Python leaves them as they were.
    """
    level = logging.INFO if verbose else logging.ERROR if quiet else logging.WARNING
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(f"{prog}: %(levelname)s: %(message)s"))
    package = logging.getLogger("vobject")
    loggers = [package] + [
        logging.getLogger(name) for name in logging.root.manager.loggerDict if name.startswith("vobject.")
    ]
    saved = [(lg, lg.level, lg.handlers[:], lg.propagate) for lg in loggers]
    for lg in loggers:
        lg.handlers = []
        lg.setLevel(logging.NOTSET)
        lg.propagate = True
    package.handlers = [handler]
    package.setLevel(level)
    package.propagate = False
    try:
        yield logging.getLogger("vobject.cli")
    finally:
        for lg, lg_level, handlers, propagate in saved:
            lg.setLevel(lg_level)
            lg.handlers = handlers
            lg.propagate = propagate


def run(prog, command):
    """Run command(); report errors on standard error; return the exit status."""
    try:
        status = command()
    except CommandError as e:
        print(f"{prog}: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print(f"{prog}: interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
    except BrokenPipeError:
        # The reader went away (e.g. `vobject tz ... | head`): stop quietly.
        # Point stdout at devnull so Python's own flush at exit doesn't fail.
        with contextlib.suppress(OSError, ValueError):
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return EXIT_ERROR
    return EXIT_OK if status is None else status
