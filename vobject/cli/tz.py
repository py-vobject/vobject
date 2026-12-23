"""``vobject tz`` (and ``change_tz``): convert the times of events in an iCalendar file to another time zone."""

import sys
from argparse import ArgumentParser
from datetime import datetime

import pytz
from dateutil import tz

import vobject
from vobject.cli import _common

version = vobject.VERSION


def change_tz(cal, new_timezone, default, utc_only=False, utc_tz=vobject.icalendar.utc):
    """
    Change the timezone of the specified component.

    Args:
        cal (Component): the component to change
        new_timezone (tzinfo): the timezone to change to
        default (tzinfo): a timezone to assume if the dtstart or dtend in cal doesn't have an existing timezone
        utc_only (bool): only convert dates that are in utc
        utc_tz (tzinfo): the tzinfo to compare to for UTC when processing utc_only=True.  A datetime counts
            as UTC if vobject would write it with a Z, as with datetime.timezone.utc or ZoneInfo("Etc/UTC").
    """

    for vevent in getattr(cal, "vevent_list", []):
        start = getattr(vevent, "dtstart", None)
        end = getattr(vevent, "dtend", None)
        for node in (start, end):
            if node:
                dt = node.value
                if isinstance(dt, datetime) and (not utc_only or vobject.icalendar.tzinfo_eq(dt.tzinfo, utc_tz)):
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=default)
                    node.value = dt.astimezone(new_timezone)


def show_timezones():
    for tz_string in pytz.all_timezones:
        print(tz_string)


def convert_events(utc_only, ics_file, timezone_="UTC"):
    new_timezone = tz.gettz(timezone_)
    if new_timezone is None:
        # tz.gettz() returns None for an unknown name, and astimezone(None)
        # would convert to this computer's local time.
        raise ValueError(f"Unknown timezone: {timezone_}")

    print(f'Converting {"only UTC" if utc_only else "all"} events')

    print(f"... Reading {ics_file}")
    with open(ics_file, "r") as f:
        cal = vobject.readOne(f)
    change_tz(cal, new_timezone=new_timezone, default=tz.gettz("UTC"), utc_only=utc_only)

    out_name = f"{ics_file}.converted"
    print(f"... Writing {out_name}")
    with open(out_name, "wb") as out:
        cal.serialize(out)

    print("Done")


def main(argv=None, prog=None):
    """``vobject tz``: convert to a time zone, reading files or stdin, writing stdout, -o or --in-place."""
    parser = ArgumentParser(
        prog=prog,
        description="Convert the times of the events in iCalendar files to another time zone.",
        epilog="With no FILE, or '-', read standard input.  Without -o or --in-place, write to standard output.",
    )
    parser.add_argument("-l", "--list", action="store_true", help="list the time zone names, and exit")
    parser.add_argument("-u", "--only-utc", dest="utc", action="store_true", help="only convert UTC date-times")
    parser.add_argument("zone", nargs="?", metavar="ZONE", help="the time zone to convert to, e.g. Europe/Berlin")
    _common.add_input_arguments(parser)
    _common.add_output_arguments(parser)
    _common.add_message_arguments(parser)
    # Intermixed, so options can come between files, also on Python < 3.12.
    args = parser.parse_intermixed_args(argv)
    prog = parser.prog

    if args.list:
        show_timezones()
        return _common.EXIT_OK
    if args.zone is None:
        parser.error("the time zone to convert to is required (see --list)")
    new_timezone = tz.gettz(args.zone)
    if new_timezone is None:
        # tz.gettz() returns None for an unknown name, and astimezone(None)
        # would convert to this computer's local time.
        parser.error(f"unknown time zone: {args.zone} (see --list)")
    files = args.files or ["-"]
    if args.in_place and "-" in files:
        parser.error("--in-place needs files, not standard input")

    def convert():
        with _common.messages(prog, args.verbose, args.quiet) as log:
            results = []
            for path in files:
                log.info("converting %s", _common.input_name(path))
                objects = _common.read_objects(path, args.strict)
                for obj in objects:
                    change_tz(obj, new_timezone=new_timezone, default=tz.gettz("UTC"), utc_only=args.utc)
                data = _common.serialize(objects)
                if args.in_place:
                    _common.write_file(path, data)
                else:
                    results.append(data)
            if not args.in_place:
                _common.write_output(b"".join(results), args.output)

    return _common.run(prog, convert)


def legacy_main(argv=None, prog=None):
    """The deprecated ``change_tz`` command: one file, written to FILE.converted."""
    args = get_arguments(argv, prog)
    if args.list:
        show_timezones()
    elif args.ics_file:
        if tz.gettz(args.timezone) is None:
            name = prog or "change_tz"
            sys.exit(f"{name}: unknown timezone: {args.timezone} (use -l to list time zones)")
        convert_events(utc_only=args.utc, ics_file=args.ics_file, timezone_=args.timezone)


def get_arguments(argv=None, prog=None):
    """The deprecated ``change_tz`` command's arguments."""
    parser = ArgumentParser(
        prog=prog, description="Convert the times of the events in an iCalendar file to another time zone."
    )
    parser.add_argument("-V", "--version", action="version", version=vobject.VERSION)

    parser.add_argument(
        "-u", "--only-utc", dest="utc", action="store_true", default=False, help="Only change UTC events."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("-l", "--list", dest="list", action="store_true", default=False, help="List available timezones")
    group.add_argument("ics_file", nargs="?", help="The ics file to process")
    parser.add_argument("timezone", nargs="?", default="UTC", help="The timezone to convert to")

    return parser.parse_args(argv)


if __name__ == "__main__":
    sys.exit(main())
