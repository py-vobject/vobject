import datetime
import pickle

import pytest

import vobject
from vobject.values import ClientPidMap, DateAndOrTime, Gender, Geo, LanguageTag, Timestamp, Uri, UtcOffset

UTC = datetime.timezone.utc

ALL_VALUES = [
    (Uri, "http://nomis80.org"),
    (Uri, "data:image/png;base64,iVBORw0KGgo="),
    (LanguageTag, "fr-CA"),
    (UtcOffset, "-0500"),
    (DateAndOrTime, "--0203"),
    (Gender, "M;Fellow"),
    (ClientPidMap, "1;urn:uuid:3df403f4-5924-4bb7-b077-3c711d9eb34b"),
    (Geo, "geo:46.772673,-71.282945"),
]


# ------------------------------------------------------------------ shared behaviour


@pytest.mark.parametrize("cls,text", ALL_VALUES)
def test_value_is_the_text(cls, text):
    """Each value is a str equal to its text, so it can stand in for one."""
    value = cls(text)
    assert isinstance(value, str)
    assert value == text and str(value) == text
    assert hash(value) == hash(text)
    assert repr(value) == f"{cls.__name__}({text!r})"


@pytest.mark.parametrize("cls,text", ALL_VALUES)
def test_value_pickles(cls, text):
    value = cls(text)
    copy = pickle.loads(pickle.dumps(value))
    assert type(copy) is cls and copy == value and copy.__dict__ == value.__dict__


@pytest.mark.parametrize("cls,text", ALL_VALUES)
def test_value_needs_str(cls, text):
    with pytest.raises(TypeError):
        cls(text.encode())


# --------------------------------------------------------------------------- Uri


@pytest.mark.parametrize(
    "text,scheme",
    [
        ("http://www.viagenie.ca/simon.perreault/simon.asc", "http"),
        ("tel:+1-418-656-9254;ext=102", "tel"),
        ("urn:uuid:03a0e51f-d1aa-4385-8a53-e29025acd8af", "urn"),
        ("mailto:simon.perreault@viagenie.ca", "mailto"),
        ("HTTPS://example.com/", "https"),
        ("xmpp:alice@example.com", "xmpp"),
        ("no scheme here", None),
        ("", None),
    ],
)
def test_uri_scheme(text, scheme):
    uri = Uri(text)
    assert uri.scheme == scheme
    assert uri.media_type is None and uri.media_type_params is None and uri.data is None


def test_uri_data_base64():
    """The PHOTO value that vCard 3.0 handling cuts at the comma."""
    uri = Uri("data:image/png;base64,iVBORw0KGgo=")
    assert uri.scheme == "data"
    assert uri.media_type == "image/png"
    assert uri.media_type_params == ""
    assert uri.data == b"\x89PNG\r\n\x1a\n"


def test_uri_data_percent_encoded_with_params():
    uri = Uri("data:text/plain;charset=UTF-8,Caf%C3%A9%2C%20ok")
    assert uri.media_type == "text/plain"
    assert uri.media_type_params == "charset=UTF-8"
    assert uri.data == "Café, ok".encode()


def test_uri_data_default_media_type():
    uri = Uri("data:,hello")
    assert uri.media_type == "text/plain" and uri.data == b"hello"


@pytest.mark.parametrize("text", ["data:image/png;base64", "data:image/png;base64,not base64!"])
def test_uri_data_invalid(text):
    uri = Uri(text)  # parsing is lenient; only decoding fails
    with pytest.raises(ValueError):
        uri.data  # pylint: disable=pointless-statement


def test_uri_from_data():
    uri = Uri.from_data(b"\x89PNG\r\n\x1a\n", "image/png")
    assert uri == "data:image/png;base64,iVBORw0KGgo="
    assert type(uri) is Uri and uri.data == b"\x89PNG\r\n\x1a\n"


def test_uri_from_text_data():
    uri = Uri.from_text_data("Café, ok".encode(), "text/plain;charset=UTF-8")
    assert uri == "data:text/plain;charset=UTF-8,Caf%C3%A9%2C%20ok"
    assert uri.data == "Café, ok".encode()


# ------------------------------------------------------------------- LanguageTag


@pytest.mark.parametrize(
    "text,subtags", [("en", ("en",)), ("fr-CA", ("fr", "CA")), ("zh-Hant-TW", ("zh", "Hant", "TW")), ("EN", ("EN",))]
)
def test_language_tag(text, subtags):
    tag = LanguageTag(text)
    assert tag.subtags == subtags
    assert tag.primary == subtags[0].lower()


@pytest.mark.parametrize("text", ["", "en_US", "en-", "-en", "toolongtag", "fr CA"])
def test_language_tag_invalid(text):
    with pytest.raises(ValueError):
        LanguageTag(text)


# --------------------------------------------------------------------- UtcOffset


@pytest.mark.parametrize(
    "text,minutes", [("-0500", -300), ("+0530", 330), ("+05", 300), ("-05:00", -300), ("+0000", 0), ("-0000", 0)]
)
def test_utc_offset(text, minutes):
    assert UtcOffset(text).offset == datetime.timedelta(minutes=minutes)


@pytest.mark.parametrize("text", ["", "0500", "-5", "-05:0", "+2400", "-0560", "Z", "-05:00:00"])
def test_utc_offset_invalid(text):
    with pytest.raises(ValueError):
        UtcOffset(text)


@pytest.mark.parametrize("minutes,text", [(-300, "-0500"), (330, "+0530"), (0, "+0000"), (-90, "-0130")])
def test_utc_offset_from_timedelta(minutes, text):
    offset = UtcOffset.from_timedelta(datetime.timedelta(minutes=minutes))
    assert offset == text and type(offset) is UtcOffset


@pytest.mark.parametrize("delta", [datetime.timedelta(seconds=30), datetime.timedelta(hours=24)])
def test_utc_offset_from_timedelta_invalid(delta):
    with pytest.raises(ValueError):
        UtcOffset.from_timedelta(delta)


# ----------------------------------------------------------------- DateAndOrTime

# (text, (year, month, day, hour, minute, second), utc offset in minutes)
DATE_AND_OR_TIME = [
    # RFC 6350 section 4.3.1 DATE examples
    ("19850412", (1985, 4, 12, None, None, None), None),
    ("1985-04", (1985, 4, None, None, None, None), None),
    ("1985", (1985, None, None, None, None, None), None),
    ("--0412", (None, 4, 12, None, None, None), None),
    ("--04", (None, 4, None, None, None, None), None),
    ("---12", (None, None, 12, None, None, None), None),
    # section 4.3.2 TIME examples (written after T in date-and-or-time)
    ("T102200", (None, None, None, 10, 22, 0), None),
    ("T1022", (None, None, None, 10, 22, None), None),
    ("T10", (None, None, None, 10, None, None), None),
    ("T-2200", (None, None, None, None, 22, 0), None),
    ("T--00", (None, None, None, None, None, 0), None),
    ("T102200Z", (None, None, None, 10, 22, 0), 0),
    ("T102200-0800", (None, None, None, 10, 22, 0), -480),
    # section 4.3.3 DATE-TIME examples
    ("19961022T140000", (1996, 10, 22, 14, 0, 0), None),
    ("--1022T1400", (None, 10, 22, 14, 0, None), None),
    ("---22T14", (None, None, 22, 14, None, None), None),
    # the RFC 6350 section 8 example card
    ("--0203", (None, 2, 3, None, None, None), None),
    ("20090808T1430-0500", (2009, 8, 8, 14, 30, None), -300),
    # ISO 8601 extended forms, as vCard 3.0 data writes them
    ("1963-09-21", (1963, 9, 21, None, None, None), None),
    ("--09-21", (None, 9, 21, None, None, None), None),
    ("1963-09-21T14:30:00Z", (1963, 9, 21, 14, 30, 0), 0),
    ("T14:30-05:00", (None, None, None, 14, 30, None), -300),
    ("20161231T235960Z", (2016, 12, 31, 23, 59, 60), 0),
]


@pytest.mark.parametrize("text,fields,offset", DATE_AND_OR_TIME)
def test_date_and_or_time(text, fields, offset):
    value = DateAndOrTime(text)
    assert (value.year, value.month, value.day, value.hour, value.minute, value.second) == fields
    assert value.utc_offset == (None if offset is None else datetime.timedelta(minutes=offset))
    assert value.has_date == any(f is not None for f in fields[:3])
    assert value.has_time == any(f is not None for f in fields[3:])


@pytest.mark.parametrize(
    "text",
    [
        "",
        "T",
        "1985041",
        "19851301",
        "19850230",
        "--1301",
        "---32",
        "T2500",
        "T1060",
        "T1000+2500",
        "1985T10",  # date-time needs a full or --MMDD / ---DD date
        "1985-04T10",
        "--04T10",
        "19850412T-2200",  # ... and a time starting with the hour
        "19850412T",
        "April 12",
        "1985-04-12 10:22",
    ],
)
def test_date_and_or_time_invalid(text):
    with pytest.raises(ValueError):
        DateAndOrTime(text)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("19850412", datetime.date(1985, 4, 12)),
        ("1963-09-21", datetime.date(1963, 9, 21)),
        ("19961022T140000", datetime.datetime(1996, 10, 22, 14, 0, 0)),
        ("1963-09-21T14:30:00Z", datetime.datetime(1963, 9, 21, 14, 30, 0, tzinfo=UTC)),
        (
            "20090808T1430-0500",
            datetime.datetime(2009, 8, 8, 14, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=-5))),
        ),
        ("T102200", datetime.time(10, 22, 0)),
        ("T10", datetime.time(10, 0, 0)),
        ("T102200Z", datetime.time(10, 22, 0, tzinfo=UTC)),
        # partial values have no Python equivalent
        ("--0203", None),
        ("1985", None),
        ("1985-04", None),
        ("---22T14", None),
        ("T-2200", None),
        ("20161231T235960Z", None),
    ],
)
def test_date_and_or_time_to_python(text, expected):
    assert DateAndOrTime(text).to_python() == expected


@pytest.mark.parametrize(
    "value,text",
    [
        (datetime.date(1985, 4, 12), "19850412"),
        (datetime.date(999, 4, 12), "09990412"),
        (datetime.date(1, 1, 1), "00010101"),
        (datetime.datetime(999, 10, 22, 14, 0, 0), "09991022T140000"),
        (datetime.datetime(1996, 10, 22, 14, 0, 0), "19961022T140000"),
        (datetime.datetime(1996, 10, 22, 14, 0, 0, 999999, tzinfo=UTC), "19961022T140000Z"),
        (
            datetime.datetime(2009, 8, 8, 14, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=-5))),
            "20090808T143000-0500",
        ),
        (datetime.time(10, 22), "T102200"),
        (datetime.time(10, 22, tzinfo=datetime.timezone(datetime.timedelta(hours=5, minutes=30))), "T102200+0530"),
    ],
)
def test_date_and_or_time_from_python(value, text):
    result = DateAndOrTime.from_python(value)
    assert result == text and type(result) is DateAndOrTime


def test_vcard40_bday_before_year_1000():
    card = vobject.vCard("4.0")
    card.add("fn").value = "x"
    card.add("bday").value = datetime.date(999, 5, 6)
    text = card.serialize()
    assert "BDAY:09990506\r\n" in text
    assert vobject.readOne(text).bday.value.to_python() == datetime.date(999, 5, 6)


def test_date_and_or_time_from_python_invalid():
    with pytest.raises(TypeError):
        DateAndOrTime.from_python("19850412")


# ------------------------------------------------------------------------ Gender


@pytest.mark.parametrize(
    "text,sex,identity",
    [
        # RFC 6350 section 6.2.7 examples
        ("M", "M", None),
        ("F", "F", None),
        ("M;Fellow", "M", "Fellow"),
        ("F;grrrl", "F", "grrrl"),
        ("O;intersex", "O", "intersex"),
        (";it's complicated", "", "it's complicated"),
        # kept distinct from "M", so it round-trips
        ("M;", "M", ""),
        ("", "", None),
        # escaped text in the identity
        ("O;two\\; parts\\, here\\nnext", "O", "two; parts, here\nnext"),
        ("O;a;b", "O", "a;b"),
        # an unknown sex is kept, not rejected
        ("X", "X", None),
    ],
)
def test_gender(text, sex, identity):
    gender = Gender(text)
    assert gender.sex == sex and gender.identity == identity


@pytest.mark.parametrize(
    "sex,identity,text",
    [
        ("M", None, "M"),
        ("m", None, "M"),
        ("M", "Fellow", "M;Fellow"),
        ("", "it's complicated", ";it's complicated"),
        ("O", "two; parts, here\nnext", "O;two\\; parts\\, here\\nnext"),
    ],
)
def test_gender_make(sex, identity, text):
    gender = Gender.make(sex, identity)
    assert gender == text and type(gender) is Gender
    assert Gender(text).identity == identity


def test_gender_make_invalid():
    with pytest.raises(ValueError):
        Gender.make("X")


# ------------------------------------------------------------------ ClientPidMap


def test_client_pid_map():
    """RFC 6350 section 6.7.7 example."""
    value = ClientPidMap("1;urn:uuid:3df403f4-5924-4bb7-b077-3c711d9eb34b")
    assert value.source_id == 1
    assert value.uri == "urn:uuid:3df403f4-5924-4bb7-b077-3c711d9eb34b"
    assert type(value.uri) is Uri and value.uri.scheme == "urn"


def test_client_pid_map_make():
    value = ClientPidMap.make(2, "urn:uuid:d89c9c7a-2e1b-4832-82de-7e992d95faa5")
    assert value == "2;urn:uuid:d89c9c7a-2e1b-4832-82de-7e992d95faa5" and type(value) is ClientPidMap


@pytest.mark.parametrize("text", ["", "1", "1;", ";urn:x", "0;urn:x", "a;urn:x", "-1;urn:x"])
def test_client_pid_map_invalid(text):
    with pytest.raises(ValueError):
        ClientPidMap(text)


# --------------------------------------------------------------------------- Geo


@pytest.mark.parametrize(
    "text,lat,lon,alt,is_uri",
    [
        ("geo:46.772673,-71.282945", 46.772673, -71.282945, None, True),  # RFC 6350 section 8
        ("geo:37.786971,-122.399677", 37.786971, -122.399677, None, True),  # section 6.5.2
        ("GEO:1,2", 1.0, 2.0, None, True),
        ("geo:48.2010,16.3695,183", 48.201, 16.3695, 183.0, True),  # RFC 5870 examples
        ("geo:48.198634,16.371648;crs=wgs84;u=40", 48.198634, 16.371648, None, True),
        ("37.386013;-122.082932", 37.386013, -122.082932, None, False),  # RFC 2426 section 3.4.2
        ("37.386013,-122.082932", 37.386013, -122.082932, None, False),
        ("-90;180", -90.0, 180.0, None, False),
    ],
)
def test_geo(text, lat, lon, alt, is_uri):
    geo = Geo(text)
    assert (geo.latitude, geo.longitude, geo.altitude, geo.is_uri) == (lat, lon, alt, is_uri)
    if is_uri:
        assert type(geo.uri) is Uri and geo.uri == text
    else:
        assert geo.uri is None


@pytest.mark.parametrize("text", ["", "geo:", "geo:46.7", "geo:91,0", "0;181", "here", "1;2;3", "geo:a,b"])
def test_geo_invalid(text):
    with pytest.raises(ValueError):
        Geo(text)


@pytest.mark.parametrize(
    "version,text",
    [("4.0", "geo:46.772673,-71.282945"), ("3.0", "46.772673;-71.282945"), ("2.1", "46.772673,-71.282945")],
)
def test_geo_from_coordinates(version, text):
    geo = Geo.from_coordinates(46.772673, -71.282945, version)
    assert geo == text and type(geo) is Geo


def test_geo_from_coordinates_invalid():
    with pytest.raises(ValueError):
        Geo.from_coordinates(1, 2, "5.0")


# ----------------------------------------------------------------- Timestamp


@pytest.mark.parametrize("text", ["19961022T140000", "19961022T140000Z", "19961022T140000-05", "1995-10-31T22:27:10Z"])
def test_timestamp(text):
    value = Timestamp(text)
    assert str(value) == text
    assert isinstance(value.to_python(), datetime.datetime)
    assert isinstance(value, DateAndOrTime)


@pytest.mark.parametrize("text", ["19961022", "T140000", "--1022T1400", "19961022T14", "circa 1800"])
def test_not_timestamp(text):
    with pytest.raises(ValueError):
        Timestamp(text)
