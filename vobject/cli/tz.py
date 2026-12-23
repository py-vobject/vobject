"""``vobject tz`` (and ``change_tz``): convert the times of events in an iCalendar file to another time zone."""

import sys
from argparse import ArgumentParser
from datetime import datetime

import pytz
from dateutil import tz

import vobject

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
    args = get_arguments(argv, prog)
    if args.list:
        show_timezones()
    elif args.ics_file:
        if tz.gettz(args.timezone) is None:
            name = prog or "change_tz"
            sys.exit(f"{name}: unknown timezone: {args.timezone} (use -l to list time zones)")
        convert_events(utc_only=args.utc, ics_file=args.ics_file, timezone_=args.timezone)


def get_arguments(argv=None, prog=None):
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
    try:
        main()
    except KeyboardInterrupt:
        print("Aborted")
