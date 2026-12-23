"""The vobject command, and the old ics_diff and change_tz commands."""

import os
import subprocess
import sys

import pytest

from vobject import VERSION, cli


def run_cli_tool(command: list[str]):
    return subprocess.run(command, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("command", [["vobject"], [sys.executable, "-m", "vobject"]], ids=["script", "python -m"])
def test_vobject_command(command):
    for option in ("--version", "-V", "version"):
        result = run_cli_tool(command + [option])
        assert result.returncode == 0
        assert result.stdout.strip() == VERSION

    result = run_cli_tool(command + ["tz", "--help"])
    assert result.returncode == 0
    assert result.stdout.startswith("usage: vobject tz ")


def test_change_tz():
    result = run_cli_tool(["change_tz", "--version"])
    assert result.returncode == 0
    assert "change_tz: this command is deprecated; use 'vobject tz' instead" in result.stderr

    result = run_cli_tool(["change_tz"])
    assert result.returncode == 2
    assert "one of the arguments -l/--list ics_file is required" in result.stderr


def test_ics_diff():
    result = run_cli_tool(["ics_diff", "--version"])
    assert result.returncode == 0
    assert "ics_diff: this command is deprecated; use 'vobject diff' instead" in result.stderr

    result = run_cli_tool(["ics_diff"])
    assert result.returncode == 2
    assert "required: ics_file1, ics_file2" in result.stderr


def test_import_vobject_doesnt_load_the_tools():
    """Library users don't pay for the command-line tools."""
    code = (
        "import sys, vobject; "
        "print(sorted(m for m in sys.modules if m.startswith('vobject.cli') or m in "
        "('argparse', 'vobject.change_tz', 'vobject.ics_diff')))"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"


def test_help_doesnt_load_the_commands():
    code = (
        "import sys, contextlib, io, vobject.cli; "
        "contextlib.redirect_stdout(io.StringIO()).__enter__(); "
        "vobject.cli.main(['--help']); "
        "sys.__stdout__.write(str(sorted(m for m in sys.modules if m.startswith('vobject.cli.'))))"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"


def test_help_lists_every_command(capsys):
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    for name in list(cli.COMMANDS) + list(cli.BUILTIN_COMMANDS):
        assert f"\n  {name} " in out


def test_no_command(capsys):
    assert cli.main([]) == 2
    assert "usage: vobject" in capsys.readouterr().err


def test_unknown_command(capsys):
    assert cli.main(["frobnicate"]) == 2
    assert "unknown command 'frobnicate'" in capsys.readouterr().err


@pytest.mark.parametrize("name", sorted(cli.COMMANDS))
def test_command_help(name, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main([name, "--help"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith(f"usage: vobject {name} ")


def test_help_command(capsys):
    with pytest.raises(SystemExit):
        cli.main(["help", "diff"])
    assert capsys.readouterr().out.startswith("usage: vobject diff ")


def test_compatibility_modules():
    from vobject import change_tz, ics_diff  # pylint: disable=import-outside-toplevel

    assert change_tz.change_tz is cli.tz.change_tz
    assert ics_diff.diff is cli.diff.diff
    assert ics_diff.prettyDiff is cli.diff.prettyDiff


@pytest.mark.parametrize(
    "module,replacement", [("vobject.change_tz", "vobject.cli.tz"), ("vobject.ics_diff", "vobject.cli.diff")]
)
@pytest.mark.parametrize("enable", ["", "env", "call"])
def test_compatibility_modules_warn_when_enabled(module, replacement, enable):
    """Importing an old module warns only when deprecation warnings are on."""
    code = (
        "import warnings, vobject; warnings.simplefilter('always'); "
        + ("vobject.deprecation_warnings(True); " if enable == "call" else "")
        + "warnings.filterwarnings('error', category=vobject.VObjectDeprecationWarning); "
        + f"import {module}"
    )
    env = dict(os.environ, VOBJECT_DEPRECATION_WARNINGS="1" if enable == "env" else "0")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False, env=env)
    if enable:
        assert result.returncode != 0
        assert f"VObjectDeprecationWarning: {module} is deprecated; import from {replacement} instead" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
