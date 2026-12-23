"""
The ``vobject`` command: ``vobject <command> [options]``.

Each command is a module in this package, imported only when that command
runs, so neither ``import vobject`` nor ``vobject --help`` loads the tools.
Nothing outside this package imports it, apart from the ``vobject.change_tz``
and ``vobject.ics_diff`` compatibility modules.

``ics_diff()`` and ``change_tz()`` are the entry points of the commands' old
names: they print a deprecation notice on stderr, then run the command.
"""

import importlib
import sys

# Command name: (module, one-line summary).  Keep in alphabetical order.
COMMANDS = {
    "anonymize": ("vobject.cli.anonymize", "replace the personal details in vCard files, to share them as samples"),
    "diff": ("vobject.cli.diff", "compare the events and to-dos in two iCalendar files"),
    "tz": ("vobject.cli.tz", "convert the times of the events in an iCalendar file to another time zone"),
}


# Commands handled here, without a module.
BUILTIN_COMMANDS = {
    "help": "show this help, or a command's help ('vobject help <command>')",
    "version": "show the version number (the same as --version)",
}


def _usage():
    summaries = {name: summary for name, (_, summary) in COMMANDS.items()}
    summaries.update(BUILTIN_COMMANDS)
    width = max(len(name) for name in summaries)
    lines = [
        "usage: vobject [-h] [-V] <command> [options]",
        "",
        "Tools for iCalendar and vCard files.",
        "",
        "commands:",
    ]
    lines += [f"  {name:<{width}}  {summary}" for name, summary in sorted(summaries.items())]
    lines += [
        "",
        "options:",
        "  -h, --help     show this help message and exit",
        "  -V, --version  show program's version number and exit",
        "",
        "Run 'vobject <command> --help' for a command's options.",
    ]
    return "\n".join(lines)


def main(argv=None):
    """Run a ``vobject`` command; return its exit status."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv:
        print(_usage(), file=sys.stderr)
        return 2
    command = argv[0]
    if command in ("-h", "--help"):
        print(_usage())
        return 0
    if command == "help":
        return main(argv[1:2] + ["--help"]) if len(argv) > 1 else main(["--help"])
    if command in ("-V", "--version", "version"):
        from vobject import VERSION  # pylint: disable=import-outside-toplevel

        print(VERSION)
        return 0
    if command not in COMMANDS:
        print(f"vobject: unknown command '{command}' (see 'vobject --help')", file=sys.stderr)
        return 2
    module = importlib.import_module(COMMANDS[command][0])
    return module.main(argv[1:], prog=f"vobject {command}")


def _old_command(old, command):
    print(f"{old}: this command is deprecated; use 'vobject {command}' instead", file=sys.stderr)
    return importlib.import_module(COMMANDS[command][0]).legacy_main()


def ics_diff():
    """The ``ics_diff`` command: deprecated, use ``vobject diff``."""
    return _old_command("ics_diff", "diff")


def change_tz():
    """The ``change_tz`` command: deprecated, use ``vobject tz``."""
    return _old_command("change_tz", "tz")
