import datetime

import pytest
from dateutil import tz

from vobject.icalendar import TimezoneComponent, deltaToOffset


@pytest.mark.parametrize(
    ("seconds", "encoded"), [(1234, "+002034"), (-2670, "-004430"), (-1, "-000001"), (3600, "+0100"), (0, "+0000")]
)
def test_generated_vtimezone_preserves_offset_seconds(seconds, encoded):
    offset = datetime.timedelta(seconds=seconds)
    assert deltaToOffset(offset) == encoded
    # Use the recorded offsets of historical local mean times as fixed rules.
    zone = TimezoneComponent(tzinfo=tz.tzoffset("Historical offset", seconds))
    wire = zone.serialize()
    assert f"TZOFFSETTO:{encoded}" in wire
    assert f"TZOFFSETFROM:{encoded}" in wire
    assert zone.gettzinfo().utcoffset(datetime.datetime(1905, 1, 1)) == offset


@pytest.mark.parametrize("offset", [datetime.timedelta(days=1), datetime.timedelta(microseconds=-1)])
def test_unrepresentable_offset_is_rejected(offset):
    with pytest.raises(ValueError, match="UTC-OFFSET"):
        deltaToOffset(offset)
