# -*- coding: utf-8 -*-

from __future__ import print_function

import contextlib
import copy
import datetime
import io
import itertools
import pickle

import dateutil
import re
import six
import sys
import time
import unittest
import json
import logging

from dateutil import rrule as rrule_module
from dateutil.tz import tzutc
from dateutil.rrule import rrule, rruleset, WEEKLY, MONTHLY

from vobject import VERSION, base, iCalendar
from vobject import icalendar, vtimezone

from vobject.base import __behaviorRegistry as behavior_registry
from vobject.base import ContentLine, parseLine, ParseError, VObjectError
from vobject.base import readComponents, textLineToContentLine

from vobject.change_tz import change_tz

from vobject.icalendar import MultiDateBehavior, PeriodBehavior, \
    RecurringComponent, utc
from vobject.icalendar import parseDtstart, stringToTextValues, \
    stringToPeriod, timedeltaToString

two_hours = datetime.timedelta(hours=2)


def get_test_file(path):
    """
    Helper function to open and read test files.
    """
    filepath = "test_files/{}".format(path)
    if sys.version_info[0] < 3:
        # On python 2, this library operates on bytes.
        f = open(filepath, 'r')
    else:
        # On python 3, it operates on unicode. We need to specify an encoding
        # for systems for which the preferred encoding isn't utf-8 (e.g windows)
        f = open(filepath, 'r', encoding='utf-8')
    text = f.read()
    f.close()
    return text


class TestCalendarSerializing(unittest.TestCase):
    """
    Test creating an iCalendar file
    """
    max_diff = None

    def test_scratchbuild(self):
        """
        CreateCalendar 2.0 format from scratch
        """
        test_cal = get_test_file("simple_2_0_test.ics") % VERSION
        cal = base.newFromBehavior('vcalendar', '2.0')
        cal.add('vevent')
        cal.vevent.add('dtstart').value = datetime.datetime(2006, 5, 9)
        cal.vevent.add('description').value = "Test event"
        cal.vevent.add('created').value = \
            datetime.datetime(2006, 1, 1, 10,
                              tzinfo=dateutil.tz.tzical(
                                  "test_files/timezones.ics").get('US/Pacific'))
        cal.vevent.add('uid').value = "Not very random UID"
        cal.vevent.add('dtstamp').value = datetime.datetime(2017, 6, 26, 0, tzinfo=tzutc())

        cal.vevent.add('attendee').value = 'mailto:froelich@example.com'
        cal.vevent.attendee.params['CN'] = ['Fröhlich']

        # Note we're normalizing line endings, because no one got time for that.
        self.assertEqual(
            cal.serialize().replace('\r\n', '\n'),
            test_cal.replace('\r\n', '\n')
        )

    def test_unicode(self):
        """
        Test unicode characters
        """
        test_cal = get_test_file("utf8_test.ics")
        vevent = base.readOne(test_cal).vevent
        vevent2 = base.readOne(vevent.serialize())
        self.assertEqual(str(vevent), str(vevent2))

        self.assertEqual(
            vevent.summary.value,
            'The title こんにちはキティ'
        )

        if sys.version_info[0] < 3:
            test_cal = test_cal.decode('utf-8')
            vevent = base.readOne(test_cal).vevent
            vevent2 = base.readOne(vevent.serialize())
            self.assertEqual(str(vevent), str(vevent2))
            self.assertEqual(
                vevent.summary.value,
                u'The title こんにちはキティ'
            )

    def test_wrapping(self):
        """
        Should support input file with a long text field covering multiple lines
        """
        test_journal = get_test_file("journal.ics")
        vobj = base.readOne(test_journal)
        vjournal = base.readOne(vobj.serialize())
        self.assertTrue('Joe, Lisa, and Bob' in vjournal.description.value)
        self.assertTrue('Tuesday.\n2.' in vjournal.description.value)

    def test_multiline(self):
        """
        Multi-text serialization test
        """
        category = base.newFromBehavior('categories')
        category.value = ['Random category']
        self.assertEqual(
            category.serialize().strip(),
            "CATEGORIES:Random category"
        )

        category.value.append('Other category')
        self.assertEqual(
            category.serialize().strip(),
            "CATEGORIES:Random category,Other category"
        )

    def test_semicolon_separated(self):
        """
        Semi-colon separated multi-text serialization test
        """
        request_status = base.newFromBehavior('request-status')
        request_status.value = ['5.1', 'Service unavailable']
        self.assertEqual(
            request_status.serialize().strip(),
            "REQUEST-STATUS:5.1;Service unavailable"
        )

    @staticmethod
    def test_unicode_multiline():
        """
        Test multiline unicode characters
        """
        cal = iCalendar()
        cal.add('method').value = 'REQUEST'
        cal.add('vevent')
        cal.vevent.add('created').value = datetime.datetime.now()
        cal.vevent.add('summary').value = 'Классное событие'
        cal.vevent.add('description').value = ('Классное событие Классное событие Классное событие Классное событие '
                                               'Классное событие Классsdssdное событие')

        # json tries to encode as utf-8 and it would break if some chars could not be encoded
        json.dumps(cal.serialize())

    def test_missing_object_terminator(self):
        """
        Test parsing of vObject without line terminator on final line.
        """
        # Proper CRLF.
        raw = "BEGIN:VCARD\r\n" \
            + "END:VCARD"
        card = base.readOne(raw)
        self.assertIsNotNone(card)

        # Check with folded line too.
        raw = "BEGIN:VCARD\r\n" \
            + "END:\r\n" \
            + " VCARD"
        card = base.readOne(raw)
        self.assertIsNotNone(card)

        # LF-only (Unix-style).
        raw = "BEGIN:VCARD\n" \
            + "END:VCARD"
        card = base.readOne(raw)
        self.assertIsNotNone(card)

        # CR-only (old MacOS-style).
        raw = "BEGIN:VCARD\r" \
            + "END:VCARD"
        card = base.readOne(raw)
        self.assertIsNotNone(card)

    def test_parsing_folded_value(self):
        """
        Test a folded logical line, using vObject folding (a leading space).
        """
        raw = "BEGIN:XXX\r\n" \
            + "PROPERTY:start\r\n" \
            + "  middle \r\n" \
            + " end\r\n" \
            + "END:XXX\r\n"
        obj = base.readOne(raw)
        self.assertEqual(obj.contents['property'][0].value, "start middle end")

    def test_parsing_folded_value_with_blank_line(self):
        """
        Test a folded logical line, with an empty link save for the folding space.
        """
        raw = "BEGIN:XXX\r\n" \
            + "PROPERTY:start\r\n" \
            + "  pre-blank\r\n" \
            + " \r\n" \
            + "  post-blank\r\n" \
            + "  end\r\n" \
            + "END:XXX\r\n"
        obj = base.readOne(raw)
        self.assertEqual(obj.contents['property'][0].value, "start pre-blank post-blank end")

    def test_parsing_error_line_number(self):
        """
        Check that the line number reported for a parsing error is correct.
        """
        # Mismatched item names, with folded line.
        raw = "BEGIN:\r\n" \
            + " AAA\r\n" \
            + "END:BBB"
        with self.assertRaises(base.ParseError) as context:
            card = base.readOne(raw)

        # Check line number of parsing error.
        e = context.exception
        self.assertEqual(e.lineNumber, 3)

    def test_parsing_quopri_folded_value(self):
        """
        Test parsing of QUOTED-PRINTABLE folded logical lines.
        """
        raw = "PROP1;PAR1;PAR2=PV:plain text\r\n" \
            + "PROP2;PAR1;ENCODING=QUOTED-PRINTABLE:start =\r\n" \
            + "middle=\r\n" \
            + " end\r\n"  \
            + "PROP3;QUOTED-PRINTABLE:embedded newline >=0C=0A<\r\n" \
            + "PROP4:plain text\r\n"

        fp = six.StringIO(raw)
        lines = list(base.getLogicalLines(fp, allowQP=True))
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0][0], "PROP1;PAR1;PAR2=PV:plain text")
        self.assertEqual(lines[1][0], "PROP2;PAR1;ENCODING=QUOTED-PRINTABLE:start middle end")
        self.assertEqual(lines[2][0], "PROP3;QUOTED-PRINTABLE:embedded newline >=0C=0A<")
        self.assertEqual(lines[3][0], "PROP4:plain text")
        self.assertEqual(lines[0][1], 1)
        self.assertEqual(lines[1][1], 2)
        self.assertEqual(lines[2][1], 5)
        self.assertEqual(lines[3][1], 6)


    def test_parsing_quopri_marker_split_by_folding(self):
        """
        A QUOTED-PRINTABLE marker split across vObject-folded lines is still
        recognised, so the following soft line break is joined.
        """
        raw = u"PROP;ENCODING=QUOTED-PRIN\r\n TABLE:start =\r\nend\r\nPROP2:x\r\n"
        lines = list(base.getLogicalLines(six.StringIO(raw), allowQP=True))
        self.assertEqual([line for line, _ in lines], [u"PROP;ENCODING=QUOTED-PRINTABLE:start end", u"PROP2:x"])

    def test_parsing_quopri_many_folded_lines_is_linear(self):
        """
        Joining N quoted-printable soft line breaks takes time linear in N
        (it used to take about 5 s for 100,000; now well under 0.1 s).
        """
        count = 100000
        raw = u"NOTE;ENCODING=QUOTED-PRINTABLE:a=\r\n" + u"b=\r\n" * count + u"c\r\n"
        start = time.time()
        lines = list(base.getLogicalLines(six.StringIO(raw), allowQP=True))
        elapsed = time.time() - start
        self.assertEqual(lines, [(u"NOTE;ENCODING=QUOTED-PRINTABLE:a" + u"b" * count + u"c", 1)])
        self.assertTrue(elapsed < 2.0)

    def test_parsing_quopri_whitespace_only_first_line(self):
        """
        Input whose first line is only whitespace yields no logical lines
        instead of raising IndexError.
        """
        self.assertFalse(list(base.getLogicalLines(six.StringIO(u" "), allowQP=True)))
    def test_contentline_parameter_getattr(self):
        cl = textLineToContentLine("NAME;P1=P1V1,P1V2;P2=P2V1;P3;P4:VALUE\r\n")
        self.assertEqual(cl.p1_param, "P1V1")
        self.assertEqual(cl.p2_param, "P2V1")
        self.assertEqual(cl.p3_param, "P3")
        self.assertEqual(cl.p4_param, "P4")
        self.assertEqual(cl.p1_paramlist, ["P1V1", "P1V2"])
        self.assertEqual(cl.p2_paramlist, ["P2V1"])
        self.assertEqual(cl.p3_paramlist, None)
        self.assertEqual(cl.p4_paramlist, None)

    def test_contentline_parameter_setattr(self):
        cl = textLineToContentLine("NAME:VALUE\r\n")
        self.assertEqual(len(cl.params), 0)
        self.assertEqual(len(cl.singletonparams), 0)

        cl.p1_param = None
        self.assertEqual(len(cl.singletonparams), 1)
        self.assertEqual(cl.singletonparams[0], "P1")

        cl.p2_param = None
        self.assertEqual(len(cl.singletonparams), 2)
        self.assertEqual(cl.singletonparams[0], "P1")
        self.assertEqual(cl.singletonparams[1], "P2")

        cl.p3_param = "P3V1"
        self.assertEqual(len(cl.params), 1)
        self.assertEqual("P3" in cl.params, True)
        self.assertEqual(cl.params["P3"], ["P3V1"])

        cl.p3_param = "P3V2"
        self.assertEqual(len(cl.params), 1)
        self.assertEqual("P3" in cl.params, True)
        self.assertEqual(cl.params["P3"], ["P3V2"])

        cl.p3_param = ["P3V1", "P3V2"]
        self.assertEqual(len(cl.params), 1)
        self.assertEqual("P3" in cl.params, True)
        self.assertEqual(cl.params["P3"], ["P3V1", "P3V2"])

        cl.p4_paramlist = ["P4V1", "P4V2"]
        self.assertEqual(len(cl.params), 2)
        self.assertEqual("P4" in cl.params, True)
        self.assertEqual(cl.params["P4"], ["P4V1", "P4V2"])

        with self.assertRaises(VObjectError) as error:
            cl.p4_paramlist = None
        self.assertEqual(error.exception.msg, "Cannot set standalone parameter using _paramlist suffix")
        self.assertEqual(cl.params["P4"], ["P4V1", "P4V2"])

        with self.assertRaises(VObjectError) as error:
            cl.p4_paramlist = ("no", "nein", "non", "nyet")
        self.assertEqual(error.exception.msg, "Parameter list set to a non-list")
        self.assertEqual(cl.params["P4"], ["P4V1", "P4V2"])

    def test_contentline_parameter_delattr(self):
        cl = textLineToContentLine("NAME;P1=P1V1,P1V2;P2=P2V1;P3;P4:VALUE\r\n")
        self.assertEqual(len(cl.params), 2)
        self.assertEqual("P1" in cl.params, True)
        self.assertEqual(cl.params["P1"], ["P1V1", "P1V2"])
        self.assertEqual("P2" in cl.params, True)
        self.assertEqual(cl.params["P2"], ["P2V1"])

        self.assertEqual(len(cl.singletonparams), 2)
        self.assertEqual("P3" in cl.singletonparams, True)
        self.assertEqual("P4" in cl.singletonparams, True)

        del cl.p4_param
        self.assertEqual(len(cl.singletonparams), 1)
        self.assertEqual("P3" in cl.singletonparams, True)
        self.assertEqual("P4" in cl.singletonparams, False)

        with self.assertRaises(AttributeError) as error:
            del cl.p4_param
        self.assertEqual(error.exception.args[0], "P4")

        with self.assertRaises(VObjectError) as error:
            del cl.p3_paramlist

        del cl.p3_param
        self.assertEqual(len(cl.singletonparams), 0)

        del cl.p1_param
        self.assertEqual(len(cl.params), 1)

        del cl.p2_paramlist
        self.assertEqual(len(cl.params), 0)

    @staticmethod
    def test_ical_to_hcal():
        """
        Serializing iCalendar to hCalendar.

        Since Hcalendar is experimental and the behavior doesn't seem to want to load,
        This test will have to wait.


        tzs = dateutil.tz.tzical("test_files/timezones.ics")
        cal = base.newFromBehavior('hcalendar')
        self.assertEqual(
            str(cal.behavior),
            "<class 'vobject.hcalendar.HCalendar'>"
        )
        cal.add('vevent')
        cal.vevent.add('summary').value = "this is a note"
        cal.vevent.add('url').value = "http://microformats.org/code/hcalendar/creator"
        cal.vevent.add('dtstart').value = datetime.date(2006,2,27)
        cal.vevent.add('location').value = "a place"
        cal.vevent.add('dtend').value = datetime.date(2006,2,27) + datetime.timedelta(days = 2)

        event2 = cal.add('vevent')
        event2.add('summary').value = "Another one"
        event2.add('description').value = "The greatest thing ever!"
        event2.add('dtstart').value = datetime.datetime(1998, 12, 17, 16, 42, tzinfo = tzs.get('US/Pacific'))
        event2.add('location').value = "somewhere else"
        event2.add('dtend').value = event2.dtstart.value + datetime.timedelta(days = 6)
        hcal = cal.serialize()
        """
        #self.assertEqual(
        #    str(hcal),
        #    """<span class="vevent">
        #           <a class="url" href="http://microformats.org/code/hcalendar/creator">
        #             <span class="summary">this is a note</span>:
        #              <abbr class="dtstart", title="20060227">Monday, February 27</abbr>
        #              - <abbr class="dtend", title="20060301">Tuesday, February 28</abbr>
        #              at <span class="location">a place</span>
        #           </a>
        #        </span>
        #        <span class="vevent">
        #           <span class="summary">Another one</span>:
        #           <abbr class="dtstart", title="19981217T164200-0800">Thursday, December 17, 16:42</abbr>
        #           - <abbr class="dtend", title="19981223T164200-0800">Wednesday, December 23, 16:42</abbr>
        #           at <span class="location">somewhere else</span>
        #           <div class="description">The greatest thing ever!</div>
        #        </span>
        #    """
        #)


class TestBehaviors(unittest.TestCase):
    """
    Test Behaviors
    """
    def test_general_behavior(self):
        """
        Tests for behavior registry, getting and creating a behavior.
        """
        # Check expected behavior registry.
        self.assertEqual(
            sorted(behavior_registry.keys()),
            ['', 'ACTION', 'ADR', 'AVAILABLE', 'BUSYTYPE', 'CALSCALE',
             'CATEGORIES', 'CLASS', 'COMMENT', 'COMPLETED', 'CONTACT',
             'CREATED', 'DAYLIGHT', 'DESCRIPTION', 'DTEND', 'DTSTAMP',
             'DTSTART', 'DUE', 'DURATION', 'EXDATE', 'EXRULE', 'FN', 'FREEBUSY',
             'GEO', 'LABEL', 'LAST-MODIFIED', 'LOCATION', 'METHOD', 'N',
             'NICKNAME', 'ORG', 'PHOTO', 'PRODID', 'RDATE', 'RECURRENCE-ID', 'RELATED-TO',
             'REQUEST-STATUS', 'RESOURCES', 'RRULE', 'STANDARD', 'STATUS',
             'SUMMARY', 'TRANSP', 'TRIGGER', 'UID', 'VALARM', 'VAVAILABILITY',
             'VCALENDAR', 'VCARD', 'VEVENT', 'VFREEBUSY', 'VJOURNAL',
             'VTIMEZONE', 'VTODO']
        )

        # test get_behavior
        behavior = base.getBehavior('VCALENDAR')
        self.assertEqual(
            str(behavior),
            "<class 'vobject.icalendar.VCalendar2_0'>"
        )
        self.assertTrue(behavior.isComponent)

        self.assertEqual(
            base.getBehavior("invalid_name"),
            None
        )
        # test for ContentLine (not a component)
        non_component_behavior = base.getBehavior('RDATE')
        self.assertFalse(non_component_behavior.isComponent)

    def test_MultiDateBehavior(self):
        """
        Test MultiDateBehavior
        """
        parseRDate = MultiDateBehavior.transformToNative
        self.assertEqual(
            str(parseRDate(textLineToContentLine("RDATE;VALUE=DATE:19970304,19970504,19970704,19970904"))),
            "<RDATE{'VALUE': ['DATE']}[][datetime.date(1997, 3, 4), datetime.date(1997, 5, 4), datetime.date(1997, 7, 4), datetime.date(1997, 9, 4)]>"
        )
        self.assertEqual(
            str(parseRDate(textLineToContentLine("RDATE;VALUE=PERIOD:19960403T020000Z/19960403T040000Z,19960404T010000Z/PT3H"))),
            "<RDATE{'VALUE': ['PERIOD']}[][(datetime.datetime(1996, 4, 3, 2, 0, tzinfo=tzutc()), datetime.datetime(1996, 4, 3, 4, 0, tzinfo=tzutc())), (datetime.datetime(1996, 4, 4, 1, 0, tzinfo=tzutc()), " + ("datetime.timedelta(0, 10800)" if sys.version_info < (3,7) else "datetime.timedelta(seconds=10800)") + ")]>"
        )

    def test_periodBehavior(self):
        """
        Test PeriodBehavior
        """
        line = ContentLine('test', [], '', isNative=True)
        line.behavior = PeriodBehavior
        line.value = [(datetime.datetime(2006, 2, 16, 10), two_hours)]

        self.assertEqual(
            line.transformFromNative().value,
            '20060216T100000/PT2H'
        )
        self.assertEqual(
            line.transformToNative().value,
            [(datetime.datetime(2006, 2, 16, 10, 0),
              datetime.timedelta(0, 7200))]
        )

        line.value.append((datetime.datetime(2006, 5, 16, 10), two_hours))

        self.assertEqual(
            line.serialize().strip(),
            'TEST:20060216T100000/PT2H,20060516T100000/PT2H'
        )

    def test_rrdate_with_period(self):
        """
        Test round-trip parsing and serialization of an RRULE with
        an RDATE using a PERIOD.
        """

        raw = "BEGIN:VCALENDAR\r\n" \
            + "VERSION:2.0\r\n" \
            + "PRODID:test\r\n" \
            + "BEGIN:VEVENT\r\n" \
            + "UID:test\r\n" \
            + "DTSTART:20000101T000000Z\r\n" \
            + "DURATION:PT1H\r\n" \
            + "DTSTAMP:20000101T000000Z\r\n" \
            + "RDATE;VALUE=PERIOD:20000102T000000Z/PT2H\r\n" \
            + "RRULE:FREQ=WEEKLY\r\n" \
            + "END:VEVENT\r\n" \
            + "END:VCALENDAR\r\n"
        obj = base.readOne(raw)
        serialized = obj.serialize()
        self.assertEqual(raw, serialized)


class TestVTodo(unittest.TestCase):
    """
    VTodo Tests
    """
    def test_vtodo(self):
        """
        Test VTodo
        """
        vtodo = get_test_file("vtodo.ics")
        obj = base.readOne(vtodo)
        obj.vtodo.add('completed')
        obj.vtodo.completed.value = datetime.datetime(2015,5,5,13,30)
        self.assertEqual(obj.vtodo.completed.serialize()[0:23],
                         'COMPLETED:20150505T1330')
        obj = base.readOne(obj.serialize())
        self.assertEqual(obj.vtodo.completed.value,
                         datetime.datetime(2015,5,5,13,30))


class TestVobject(unittest.TestCase):
    """
    VObject Tests
    """
    max_diff = None

    @classmethod
    def setUpClass(cls):
        """
        Method for setting up class fixture before running tests in the class.
        Fetches test file.
        """
        cls.simple_test_cal = get_test_file("simple_test.ics")

    def test_readComponents(self):
        """
        Test if reading components correctly
        """
        cal = next(readComponents(self.simple_test_cal))

        self.assertEqual(str(cal), "<VCALENDAR| [<VEVENT| [<SUMMARY{'BLAH': ['hi!']}[]Bastille Day Party>]>]>")
        self.assertEqual(str(cal.vevent.summary), "<SUMMARY{'BLAH': ['hi!']}[]Bastille Day Party>")

    def test_parseLine(self):
        """
        Test line parsing
        """
        self.assertEqual(parseLine("BLAH:"), ('BLAH', [], '', None))
        self.assertEqual(
            parseLine("RDATE:VALUE=DATE:19970304,19970504,19970704,19970904"),
            ('RDATE', [], 'VALUE=DATE:19970304,19970504,19970704,19970904', None)
        )
        self.assertEqual(
            parseLine('DESCRIPTION;ALTREP="http://www.wiz.org":The Fall 98 Wild Wizards Conference - - Las Vegas, NV, USA'),
            ('DESCRIPTION', [['ALTREP', 'http://www.wiz.org']], 'The Fall 98 Wild Wizards Conference - - Las Vegas, NV, USA', None)
        )
        self.assertEqual(
            parseLine("EMAIL;PREF;INTERNET:john@nowhere.com"),
            ('EMAIL', [['PREF'], ['INTERNET']], 'john@nowhere.com', None)
        )
        self.assertEqual(
            parseLine('EMAIL;TYPE="blah",hah;INTERNET="DIGI",DERIDOO:john@nowhere.com'),
            ('EMAIL', [['TYPE', 'blah', 'hah'], ['INTERNET', 'DIGI', 'DERIDOO']], 'john@nowhere.com', None)
        )
        self.assertEqual(
            parseLine('item1.ADR;type=HOME;type=pref:;;Reeperbahn 116;Hamburg;;20359;'),
            ('ADR', [['type', 'HOME'], ['type', 'pref']], ';;Reeperbahn 116;Hamburg;;20359;', 'item1')
        )
        self.assertRaises(ParseError, parseLine, ":")

    def test_serialize_to_binary_stream(self):
        """
        Serializing to a binary stream writes UTF-8 bytes, including folded
        and quoted-printable lines (#84); text streams are unchanged.
        """
        cards = [
            u"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Surname\\, Firstname\r\nN:Surname;Firstname;;;\r\n"
            u"ADR;TYPE=work:;;Street str. 13\\, 12345 City\\, Deutschland;;;;\r\n"
            u"NOTE:" + u"a long note with caf\xe9 " * 6 + u"\r\nEND:VCARD\r\n",
            u"BEGIN:VCARD\r\nVERSION:2.1\r\nFN:x\r\nN:x;;;;\r\n"
            u"NOTE;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Caf=C3=A9 " + u"x" * 80 + u"\r\nEND:VCARD\r\n",
        ]
        for text in cards:
            card = base.readOne(text)
            expected = card.serialize()
            if six.PY3:
                buf = io.BytesIO()
                self.assertIs(card.serialize(buf=buf), buf)
                self.assertEqual(buf.getvalue(), expected.encode("utf-8"))
                textbuf = io.StringIO()
                card.serialize(buf=textbuf)
                self.assertEqual(textbuf.getvalue(), expected)

    def test_malformed_parameters_fail_fast(self):
        """
        A malformed parameter list used to take exponential time to reject:
        an 88-byte line took over five seconds (#149).  Run in a subprocess,
        killed after 30 seconds, so a regression fails rather than hangs.
        """
        import subprocess
        import sys
        lines = [
            "X" + ";A=b,c" * 40 + ";:v",  # a trailing empty parameter
            "X" + ";A=b,c" * 40 + "=;:v",
            "X;A" + "=" * 2000 + ";:v",
            "X;A" + "=," * 2000 + ";:v",
        ]
        code = (
            "import vobject\n"
            "from vobject.base import parseLine, readOne, ParseError\n"
            "for line in %r:\n"
            "    try:\n"
            "        parseLine(line)\n"
            "    except ParseError:\n"
            "        pass\n"
            "    try:\n"
            "        readOne('BEGIN:VCARD\\r\\nVERSION:3.0\\r\\nFN:x\\r\\nN:x;;;;\\r\\n' + line + '\\r\\nEND:VCARD\\r\\n')\n"
            "    except ParseError:\n"
            "        pass\n" % (lines,)
        )
        process = subprocess.Popen([sys.executable, "-c", code])
        deadline = time.time() + 30
        while process.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        if process.poll() is None:
            process.kill()
            process.wait()
            self.fail("rejecting malformed parameters took more than 30 seconds")
        self.assertEqual(process.returncode, 0)

    def test_parameter_lines_parse_as_before(self):
        """The faster parameter pattern accepts exactly the lines the old one did (#149)."""
        cases = [
            ("TEL;TYPE=WORK,VOICE:1", ("TEL", [["TYPE", "WORK", "VOICE"]], "1", None)),
            ("X;A=b=c:v", ("X", [["A", "b=c"]], "v", None)),
            ('X;A="q:x",y:v', ("X", [["A", "q:x", "y"]], "v", None)),
            ('X;TYPE,c="q:;,":v', ("X", [["TYPE"]], "v", None)),
            ("item1.ADR;TYPE=home;PREF:;;a;b;c;d;e", ("ADR", [["TYPE", "home"], ["PREF"]], ";;a;b;c;d;e", "item1")),
        ]
        for line, parsed in cases:
            self.assertEqual(parseLine(line), parsed)

    def test_empty_parameter_value_kept(self):
        """
        A parameter with an explicit empty value (CN=) stays a parameter and
        is written back with its '=', instead of becoming a bare (vCard 2.1
        style) parameter, which isn't valid elsewhere (backport of #225).
        """
        self.assertEqual(base.parseParams(";CN=;PARTSTAT=NEEDS-ACTION"), [["CN", ""], ["PARTSTAT", "NEEDS-ACTION"]])
        self.assertEqual(base.parseParams(";WORK;CN="), [["WORK"], ["CN", ""]])

        cal = base.readOne(
            u"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\nBEGIN:VEVENT\r\nUID:x\r\n"
            u"DTSTAMP:20240101T000000Z\r\nDTSTART;TZID=:20240101T000000\r\n"
            u"ATTENDEE;CN=;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:user@example.com\r\n"
            u"END:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        attendee = cal.vevent.attendee
        self.assertEqual(attendee.singletonparams, [])
        self.assertEqual(attendee.params["CN"], [u""])
        text = cal.serialize()
        self.assertIn(u"\r\nATTENDEE;CN=;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:user@example.com\r\n", text)
        # An empty TZID= used to be read as a time zone named "TZID".
        self.assertIn(u"\r\nDTSTART;TZID=:20240101T000000\r\n", text)

        card = base.readOne(u"BEGIN:VCARD\r\nVERSION:2.1\r\nFN:x\r\nN:x;;;;\r\nTEL;WORK;X-A=:1\r\nEND:VCARD\r\n")
        self.assertEqual(card.tel.singletonparams, ["WORK"])
        self.assertIn(u"\r\nTEL;WORK;X-A=:1\r\n", card.serialize())

    def test_line_break_in_parameter_value_raises(self):
        """
        A line break in a parameter value can't be written: it would break
        the line, and let the value add properties of its own.
        """
        for value in (u"two\nlines", u"x\r\nATTACH:http://example.com/", u"a\rb"):
            card = base.readOne(u"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:x;;;;\r\nEND:VCARD\r\n")
            card.fn.params['X-P'] = [value]
            self.assertRaises(VObjectError, card.serialize)

            cal = base.newFromBehavior('vcalendar', '2.0')
            event = cal.add('vevent')
            event.add('uid').value = u"x"
            event.add('dtstamp').value = datetime.datetime(2024, 1, 1, tzinfo=tzutc())
            event.add('dtstart').value = datetime.datetime(2024, 1, 1, tzinfo=tzutc())
            event.add('attendee').value = u"mailto:a@example.com"
            event.attendee.params['CN'] = [value]
            self.assertRaises(VObjectError, cal.serialize)

    def test_line_break_in_name_raises(self):
        """
        A line break in a name, group or parameter name set from code can't
        be written: it would break the line, and let the name add
        properties of its own.
        """
        token = u"X-A\r\nX-INJECTED:1\r\nX-B"
        for field in ("name", "group", "parameter name", "parameter"):
            card = base.readOne(u"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:x;;;;\r\nEND:VCARD\r\n")
            line = card.fn
            if field == "name":
                line.name = token
            elif field == "group":
                line.group = token
            elif field == "parameter name":
                line.params[token] = [u"v"]
            else:
                line.singletonparams.append(token)
            self.assertRaises(VObjectError, card.serialize)

        card = base.readOne(u"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:x;;;;\r\nEND:VCARD\r\n")
        card.group = token
        self.assertRaises(VObjectError, card.serialize)

    def test_fold_one_line_counts_bytes(self):
        """
        A line under 75 characters but over 75 octets must still be folded
        """
        line = u"SUMMARY:" + u"\xe9" * 40  # 48 characters, 88 octets
        buf = six.StringIO()
        base.foldOneLine(buf, line)
        folded = buf.getvalue()
        if isinstance(folded, bytes):
            folded = folded.decode("utf-8")

        physical = folded.split(u"\r\n")[:-1]
        self.assertEqual(len(physical), 2)
        for part in physical:
            self.assertTrue(len(part.encode("utf-8")) <= 75)
        self.assertEqual(folded.replace(u"\r\n ", u""), line + u"\r\n")


class TestGeneralFileParsing(unittest.TestCase):
    """
    General tests for parsing ics files.
    """
    def test_readOne(self):
        """
        Test reading first component of ics
        """
        cal = get_test_file("silly_test.ics")
        silly = base.readOne(cal)
        self.assertEqual(
            str(silly),
            "<SILLYPROFILE| [<MORESTUFF{}['asinine']this line is not folded, but in practice probably ought to be, as it is exceptionally long, and moreover demonstratively stupid>, <SILLYNAME{}[]name>, <STUFF{}[]foldedline>]>"
        )
        self.assertEqual(
            str(silly.stuff),
            "<STUFF{}[]foldedline>"
        )

    def test_importing(self):
        """
        Test importing ics
        """
        cal = get_test_file("standard_test.ics")
        c = base.readOne(cal, validate=True)
        self.assertEqual(
            str(c.vevent.valarm.trigger),
            "<TRIGGER{}[]-1 day, 0:00:00>"
        )

        self.assertEqual(
            str(c.vevent.dtstart.value),
            "2002-10-28 14:00:00-08:00"
        )
        self.assertTrue(
            isinstance(c.vevent.dtstart.value, datetime.datetime)
        )
        self.assertEqual(
            str(c.vevent.dtend.value),
            "2002-10-28 15:00:00-08:00"
        )
        self.assertTrue(
            isinstance(c.vevent.dtend.value, datetime.datetime)
        )
        self.assertEqual(
            c.vevent.dtstamp.value,
            datetime.datetime(2002, 10, 28, 1, 17, 6, tzinfo=tzutc())
        )

        vevent = c.vevent.transformFromNative()
        self.assertEqual(
            str(vevent.rrule),
            "<RRULE{}[]FREQ=Weekly;COUNT=10>"
        )

    def test_bad_stream(self):
        """
        Test bad ics stream
        """
        cal = get_test_file("badstream.ics")
        self.assertRaises(ParseError, base.readOne, cal)

    def test_bad_line(self):
        """
        Test bad line in ics file
        """
        cal = get_test_file("badline.ics")
        self.assertRaises(ParseError, base.readOne, cal)

        with _captured_vobject_log(logging.ERROR) as log:
            newcal = base.readOne(cal, ignoreUnreadable=True)
        self.assertEqual(
            str(newcal.vevent.x_bad_underscore),
            '<X-BAD-UNDERSCORE{}[]TRUE>'
        )
        self.assertTrue(any("X-BAD/SLASH" in r.getMessage() for r in log.records))

    def test_parseParams(self):
        """
        Test parsing parameters
        """
        self.assertEqual(
            base.parseParams(';ALTREP="http://www.wiz.org"'),
            [['ALTREP', 'http://www.wiz.org']]
        )
        self.assertEqual(
            base.parseParams(';ALTREP="http://www.wiz.org;;",Blah,Foo;NEXT=Nope;BAR'),
            [['ALTREP', 'http://www.wiz.org;;', 'Blah', 'Foo'],
             ['NEXT', 'Nope'], ['BAR']]
        )

    def test_quoted_printable(self):
        """
        The use of QUOTED-PRINTABLE encoding
        """
        ics_str = get_test_file("quoted-printable.ics")
        vobjs = base.readComponents(ics_str, allowQP=True)
        for vo in vobjs:
            self.assertIsNotNone(vo)
        return


class TestVcards(unittest.TestCase):
    """
    Test VCards
    """
    @classmethod
    def setUpClass(cls):
        """
        Method for setting up class fixture before running tests in the class.
        Fetches test file.
        """
        cls.test_file = get_test_file("vcard_with_groups.ics")
        cls.card = base.readOne(cls.test_file)

    def test_vcard_creation(self):
        """
        Test creating a vCard
        """
        vcard = base.newFromBehavior('vcard', '3.0')
        self.assertEqual(
            str(vcard),
            "<VCARD| []>"
        )

    def test_default_behavior(self):
        """
        Default behavior test.
        """
        card = self.card
        self.assertEqual(
            base.getBehavior('note'),
            None
        )
        self.assertEqual(
            str(card.note.value),
            "The Mayor of the great city of Goerlitz in the great country of Germany.\nNext line."
        )

    def test_with_groups(self):
        """
        vCard groups test
        """
        card = self.card
        self.assertEqual(
            str(card.group),
            'home'
        )
        self.assertEqual(
            str(card.tel.group),
            'home'
        )

        card.group = card.tel.group = 'new'
        self.assertEqual(
            str(card.tel.serialize().strip()),
            'new.TEL;TYPE=fax,voice,msg:+49 3581 123456'
        )
        self.assertEqual(
            str(card.serialize().splitlines()[0]),
            'new.BEGIN:VCARD'
        )


    def test_vcard_3_parsing(self):
        """
        VCARD 3.0 parse test
        """
        test_file = get_test_file("simple_3_0_test.ics")
        card = base.readOne(test_file)
        # value not rendering correctly?
        #self.assertEqual(
        #    card.adr.value,
        #    "<Address: Haight Street 512;\nEscape, Test\nNovosibirsk,  80214\nGnuland>"
        #)
        self.assertEqual(
            card.org.value,
            ["University of Novosibirsk", "Department of Octopus Parthenogenesis"]
        )

        for _ in range(3):
            new_card = base.readOne(card.serialize())
            self.assertEqual(new_card.org.value, card.org.value)
            card = new_card

    def test_vcard_21_parameters_separate(self):
        raw = "BEGIN:VCARD\r\n" \
            + "VERSION:2.1\r\n" \
            + "N:John;Doe;;;\r\n" \
            + "FN:John Doe\r\n" \
            + "TEL;TYPE=WORK:225\r\n" \
            + "TEL;TYPE=CELL;TYPE=PREF:+12345678901\r\n" \
            + "END:VCARD\r\n"
        card = base.readOne(raw)
        text = card.serialize()
        assert text is not None

    def test_vcard_21_parameters_combined(self):
        raw = "BEGIN:VCARD\r\n" \
            + "VERSION:2.1\r\n" \
            + "N:John;Doe;;;\r\n" \
            + "FN:John Doe\r\n" \
            + "TEL;TYPE=WORK:225\r\n" \
            + "TEL;TYPE=CELL,PREF:+12345678901\r\n" \
            + "END:VCARD\r\n"
        card = base.readOne(raw)
        text = card.serialize()
        assert text is not None

    def test_vcard_21_parameters_compact(self):
        raw = "BEGIN:VCARD\r\n" \
            + "VERSION:2.1\r\n" \
            + "N:John;Doe;;;\r\n" \
            + "FN:John Doe\r\n" \
            + "TEL;WORK:225\r\n" \
            + "TEL;CELL;PREF:+12345678901\r\n" \
            + "END:VCARD\r\n"
        card = base.readOne(raw)
        text = card.serialize()
        assert text is not None

    @staticmethod
    def _vcard(version, *lines):
        return (u"BEGIN:VCARD\r\nVERSION:" + version + u"\r\nFN:x\r\nN:x;;;;\r\n"
                + u"".join(line + u"\r\n" for line in lines) + u"END:VCARD\r\n")

    @staticmethod
    def _lines(card, name):
        text = card.serialize()
        if isinstance(text, bytes):  # Python 2
            text = text.decode('utf-8')
        return [line for line in text.split(u"\r\n") if line.startswith(name)]

    def test_vcard_21_non_base64_encoding_is_text(self):
        """
        vCard 2.1's ENCODING=8BIT and 7BIT values are text, not base64.
        """
        for encoding in (u"8BIT", u"7BIT"):
            card = base.readOne(self._vcard(u"2.1", u"NOTE;ENCODING=" + encoding + u":Caf\u00e9"))
            self.assertEqual(card.note.value, u"Caf\u00e9")
            self.assertEqual(self._lines(card, "NOTE"), [u"NOTE;ENCODING=" + encoding + u":Caf\u00e9"])

    def test_vcard_21_base64_photo_round_trip(self):
        """
        A vCard 2.1 PHOTO;ENCODING=BASE64 decodes to bytes and serializes back.
        """
        card = base.readOne(self._vcard(u"2.1", u"PHOTO;JPEG;ENCODING=BASE64:/9j/4AAQSkZJRg=="))
        self.assertEqual(card.photo.value, b"\xff\xd8\xff\xe0\x00\x10JFIF")
        self.assertEqual(self._lines(card, "PHOTO"), ["PHOTO;JPEG;ENCODING=BASE64:/9j/4AAQSkZJRg=="])

    def test_vcard_3_base64_photo_unchanged(self):
        """
        vCard 3.0 ENCODING=b, and Apple's singleton BASE64, serialize as before.
        """
        card = base.readOne(self._vcard(u"3.0", u"PHOTO;ENCODING=b;TYPE=JPEG:aGVsbG8="))
        self.assertEqual(card.photo.value, b"hello")
        self.assertEqual(self._lines(card, "PHOTO"), ["PHOTO;ENCODING=b;TYPE=JPEG:aGVsbG8="])
        card = base.readOne(self._vcard(u"3.0", u"PHOTO;BASE64:aGVsbG8="))
        self.assertEqual(self._lines(card, "PHOTO"), ["PHOTO;ENCODING=B:aGVsbG8="])

    def test_vcard_base64_str_value_uses_utf_8(self):
        """
        A text value with ENCODING=b and no CHARSET is base64-encoded as UTF-8.
        """
        card = base.readOne(self._vcard(u"3.0"))
        note = card.add('note')
        note.value = u"Caf\u00e9"
        note.encoding_param = u"b"
        self.assertEqual(self._lines(card, "NOTE"), ["NOTE;ENCODING=b:Q2Fmw6k="])

    def test_vcard_base64_str_value_uses_charset_ebcdic(self):
        """
        A text value with ENCODING=b is base64-encoded in its CHARSET, here
        EBCDIC (IBM037), and the decoded bytes are in that charset.
        """
        card = base.readOne(self._vcard(u"2.1"))
        note = card.add('note')
        note.value = u"Caf\u00e9"
        note.encoding_param = u"BASE64"
        note.charset_param = u"IBM037"
        self.assertEqual(self._lines(card, "NOTE"), ["NOTE;CHARSET=IBM037;ENCODING=BASE64:w4GGUQ=="])

        parsed = base.readOne(card.serialize())
        self.assertEqual(parsed.note.value, u"Caf\u00e9".encode("cp037"))
        self.assertEqual(parsed.note.value.decode(parsed.note.charset_param), u"Caf\u00e9")

    def test_vcard_aosp_photo_round_trip(self):
        """
        An Android 2.1 card with a photo serializes, and the photo survives.

        From PR #48, with the photo cut down to its first 150 bytes.  Note
        the ENCODING=BASE64;JPEG parameter order, folded base64, and the
        blank line ending the base64 data.
        """
        raw = (
            "BEGIN:VCARD\r\n"
            "VERSION:2.1\r\n"
            "N:;my former school;;;\r\n"
            "FN:should be ok to share\r\n"
            "TEL;HOME:+49123456789\r\n"
            "PHOTO;ENCODING=BASE64;JPEG:/9j/4AAQSkZJRgABAQAAAQABAAD/4gIoSUNDX1BST0ZJTEUAAQEAAAIYAAAAAAIQAABtbnRyU\r\n"
            " kdCIFhZWiAAAAAAAAAAAAAAAABhY3NwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAA9tY\r\n"
            " AAQAAAADTLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\r\n"
            "\r\n"
            "END:VCARD\r\n"
        )
        card = base.readOne(raw)
        photo = card.photo.value
        self.assertTrue(photo.startswith(b"\xff\xd8\xff\xe0"))
        self.assertEqual(len(photo), 150)
        self.assertEqual(base.readOne(card.serialize()).photo.value, photo)

    def test_unescaped_commas_in_single_value(self):
        """
        An unescaped comma in a single-valued text property is part of the
        value: 2.1 doesn't escape commas, and some 3.0 producers don't either.
        """
        cases = [
            (u"NOTE:Hi Laurent,\\nsee you, then", u"Hi Laurent,\nsee you, then"),
            (u"TITLE:Smith, Jones & Co", u"Smith, Jones & Co"),
            (u"NOTE:escaped\\, and not, both", u"escaped, and not, both"),
            (u"NOTE:a\\;b\\\\c", u"a;b\\c"),
            (u"X-FOO:one,two", u"one,two"),
        ]
        for version in ("2.1", "3.0"):
            for line, value in cases:
                card = base.readOne(
                    u"BEGIN:VCARD\r\nVERSION:{0}\r\nFN:x\r\nN:x;;;;\r\n{1}\r\nEND:VCARD\r\n".format(version, line)
                )
                name = line.split(u":")[0].lower()
                self.assertEqual(card.contents[name][0].value, value)

    def test_nickname_commas_not_escaped(self):
        """
        NICKNAME is a comma-separated list (RFC 2426 3.1.3): the commas
        between nicknames used to be escaped, making them one nickname.
        """
        for version in (u"3.0", u"2.1"):
            card = base.readOne(
                u"BEGIN:VCARD\r\nVERSION:" + version + u"\r\nFN:x\r\nN:x;;;;\r\nNICKNAME:Johnny,JQP\r\nEND:VCARD\r\n"
            )
            self.assertEqual(card.nickname.value, u"Johnny,JQP")
            self.assertIn(u"\r\nNICKNAME:Johnny,JQP\r\n", card.serialize())
        card = base.readOne(u"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:x;;;;\r\nEND:VCARD\r\n")
        card.add('nickname').value = u"Jo;e,Bob"
        self.assertIn(u"\r\nNICKNAME:Jo\\;e,Bob\r\n", card.serialize())

    def test_org_components_are_text(self):
        """
        ORG components are single text values in every vCard version: a
        comma is part of the text, so ORG with an unescaped comma reads as a
        string and serializes (it used to give a nested list that raised
        NativeError; Kozea/Radicale#1558, #55).
        """
        cases = [
            (u"3.0", u"Acme\\, Inc;Sales", [u"Acme, Inc", u"Sales"]),
            (u"3.0", u"Acme, Inc;Sales", [u"Acme, Inc", u"Sales"]),
            (u"2.1", u"Acme, Inc;Sales", [u"Acme, Inc", u"Sales"]),
            (u"2.1", u"A\\;B;C", [u"A;B", u"C"]),
            (u"3.0", u"Solo", [u"Solo"]),
        ]
        for version, org, value in cases:
            card = base.readOne(
                u"BEGIN:VCARD\r\nVERSION:" + version + u"\r\nFN:x\r\nN:x;;;;\r\nORG:" + org + u"\r\nEND:VCARD\r\n"
            )
            self.assertEqual(card.org.value, value)
            self.assertEqual(base.readOne(card.serialize()).org.value, value)

    def test_org_list_component_from_code_joined(self):
        """A component built as a list (as the old parser gave) is joined with commas."""
        card = base.readOne(u"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:x;;;;\r\nORG:x\r\nEND:VCARD\r\n")
        card.org.value = [[u"Acme", u" Inc"], u"Sales"]
        self.assertIn(u"ORG:Acme\\, Inc;Sales", card.serialize())

    def test_radicale_1238_3_cards_serialize(self):
        """All the vCard 2.1 corpus cards serialize, including the three ORGs with commas."""
        for card in base.readComponents(get_test_file("radicale-1238-3.ics"), allowQP=True):
            card.serialize()

    def test_list_and_structured_values_still_split(self):
        card = base.readOne(
            u"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:x;;;;\r\n"
            u"CATEGORIES:a,b\\,c\r\nADR:;;1 Main St,Apt 2;Town;;;\r\nORG:Org;Unit\r\nEND:VCARD\r\n"
        )
        self.assertEqual(card.categories.value, [u"a", u"b,c"])
        self.assertEqual(card.adr.value.street, [u"1 Main St", u"Apt 2"])
        self.assertEqual(card.org.value, [u"Org", u"Unit"])

class TestIcalendar(unittest.TestCase):
    """
    Tests for icalendar.py
    """
    max_diff = None
    def test_parseDTStart(self):
        """
        Should take a content line and return a datetime object.
        """
        self.assertEqual(
            parseDtstart(textLineToContentLine("DTSTART:20060509T000000")),
            datetime.datetime(2006, 5, 9, 0, 0)
        )

    def test_regexes(self):
        """
        Test regex patterns
        """
        self.assertEqual(
            re.findall(base.patterns['name'], '12foo-bar:yay'),
            ['12foo-bar', 'yay']
        )
        self.assertEqual(
            re.findall(base.patterns['safe_char'], 'a;b"*,cd'),
            ['a', 'b', '*', 'c', 'd']
        )
        self.assertEqual(
            re.findall(base.patterns['qsafe_char'], 'a;b"*,cd'),
            ['a', ';', 'b', '*', ',', 'c', 'd']
        )
        self.assertEqual(
            re.findall(base.patterns['param_value'],
                       '"quoted";not-quoted;start"after-illegal-quote',
                       re.VERBOSE),
            ['"quoted"', '', 'not-quoted', '', 'start', '',
             'after-illegal-quote', '']
        )
        match = base.line_re.match('TEST;ALTREP="http://www.wiz.org":value:;"')
        self.assertEqual(
            match.group('value'),
            'value:;"'
        )
        self.assertEqual(
            match.group('name'),
            'TEST'
        )
        self.assertEqual(
            match.group('params'),
            ';ALTREP="http://www.wiz.org"'
        )

    def test_stringToTextValues(self):
        """
        Test string lists
        """
        self.assertEqual(
            stringToTextValues(''),
            ['']
        )
        self.assertEqual(
            stringToTextValues('abcd,efgh'),
            ['abcd', 'efgh']
        )

    def test_stringToTextValues_trailing_backslash(self):
        """
        A lone backslash at the end of a value is kept as it is (#250).
        """
        self.assertEqual(stringToTextValues('abc\\'), ['abc\\'])
        self.assertEqual(stringToTextValues('a,b\\'), ['a', 'b\\'])
        self.assertEqual(stringToTextValues('\\'), ['\\'])
        self.assertEqual(stringToTextValues('a\\\\'), ['a\\'])
        self.assertEqual(stringToTextValues('a\\\\\\'), ['a\\\\'])
        self.assertEqual(stringToTextValues('a;b\\', listSeparator=';'), ['a', 'b\\'])

    def test_trailing_backslash_in_text_property(self):
        """
        A text value ending in a lone backslash doesn't gain "eof" (#250).
        """
        cal = base.readOne(
            'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:C:\\\r\n'
            'CATEGORIES:a,b\\\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
        )
        self.assertEqual(cal.vevent.summary.value, 'C:\\')
        self.assertEqual(cal.vevent.categories.value, ['a', 'b\\'])
        self.assertTrue('SUMMARY:C:\\\\\r\n' in cal.serialize())
        card = base.readOne('BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\\\r\nEND:VCARD\r\n')
        self.assertEqual(card.fn.value, 'x\\')

    def test_stringToPeriod(self):
        """
        Test datetime strings
        """
        self.assertEqual(
            stringToPeriod("19970101T180000Z/19970102T070000Z"),
            (datetime.datetime(1997, 1, 1, 18, 0, tzinfo=tzutc()),
             datetime.datetime(1997, 1, 2, 7, 0, tzinfo=tzutc()))
        )
        self.assertEqual(
            stringToPeriod("19970101T180000Z/PT1H"),
            (datetime.datetime(1997, 1, 1, 18, 0, tzinfo=tzutc()),
             datetime.timedelta(0, 3600))
        )

    def test_timedeltaToString(self):
        """
        Test timedelta strings
        """
        self.assertEqual(
            timedeltaToString(two_hours),
            'PT2H'
        )
        self.assertEqual(
            timedeltaToString(datetime.timedelta(minutes=20)),
            'PT20M'
        )

    def test_generated_uids_are_random_uuids(self):
        """
        Generated UIDs are random UUIDs, distinct per component and kept on
        later serializations; a UID set by the caller is kept.  They used to
        include the local hostname (backport of #232).
        """
        import socket
        import uuid
        cal = base.newFromBehavior('vcalendar', '2.0')
        cal.add('vevent')
        cal.add('vevent')
        text = cal.serialize()
        uids = [event.uid.value for event in cal.vevent_list]
        self.assertEqual([uuid.UUID(uid).version for uid in uids], [4, 4])
        self.assertNotEqual(uids[0], uids[1])
        self.assertNotIn(socket.gethostname(), text)
        self.assertEqual(cal.serialize(), text)

        cal = base.newFromBehavior('vcalendar', '2.0')
        cal.add('vevent').add('uid').value = u"existing-calendar-uid"
        self.assertEqual(base.readOne(cal.serialize()).vevent.uid.value, u"existing-calendar-uid")

    def test_vtimezone_multi_value_rdate(self):
        """
        Every value of a multi-value RDATE in a VTIMEZONE observance is a
        transition (#244): it was read as text, so only the first value was
        kept, and since 0.9.11 the whole line failed to parse.
        """
        source = (
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
            "BEGIN:VTIMEZONE\r\nTZID:Europe/Rome\r\n"
            "BEGIN:DAYLIGHT\r\nDTSTART:19710523T000000\r\n"
            "RDATE:19710523T000000,19720528T000000\r\n"
            "TZNAME:CEST\r\nTZOFFSETFROM:+0100\r\nTZOFFSETTO:+0200\r\n"
            "END:DAYLIGHT\r\n"
            "BEGIN:STANDARD\r\nDTSTART:19710926T010000\r\n"
            "RDATE:19710926T010000,19721001T010000\r\n"
            "TZNAME:CET\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\n"
            "END:STANDARD\r\nEND:VTIMEZONE\r\nEND:VCALENDAR\r\n"
        )
        one, two = datetime.timedelta(hours=1), datetime.timedelta(hours=2)
        expected = [two, one, one, two, two, one]

        def offsets(tzinfo):
            return [tzinfo.utcoffset(datetime.datetime(*args)) for args in (
                (1971, 7, 1, 12), (1971, 12, 1, 12), (1972, 5, 27, 12),
                (1972, 7, 1, 12), (1972, 9, 30, 12), (1972, 10, 2, 12))]

        cal = base.readOne(source)
        self.assertEqual(offsets(cal.vtimezone.gettzinfo()), expected)
        native = base.readOne(source)
        native.vtimezone.transformToNative()
        self.assertEqual(offsets(native.vtimezone.tzinfo), expected)
        reparsed = base.readOne(cal.serialize())
        self.assertEqual(offsets(reparsed.vtimezone.gettzinfo()), expected)

    def test_leap_second(self):
        """
        RFC 5545 3.3.12: second 60 (a positive leap second) is read as 59.
        A DTSTART with one used to fail to parse as a DATE-TIME and be read
        as an all-day DATE instead (backport of #240).
        """
        expected = datetime.datetime(2016, 12, 31, 23, 59, 59, tzinfo=tzutc())
        cal = base.readOne(
            u"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\nBEGIN:VEVENT\r\nUID:leap\r\n"
            u"DTSTAMP:20260101T000000Z\r\nDTSTART:20161231T235960Z\r\n"
            u"RDATE;VALUE=PERIOD:20161231T235960Z/PT1H\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        self.assertEqual(cal.vevent.dtstart.value, expected)
        self.assertEqual(cal.vevent.rdate.value[0][0], expected)
        self.assertIn(u"DTSTART:20161231T235959Z", cal.serialize())
        for strict in (False, True):
            self.assertEqual(icalendar.stringToDateTime("19970630T235960Z", strict=strict).second, 59)

    def test_delta_to_offset(self):
        """Test deltaToOffset() function."""

        # Sydney
        delta = datetime.timedelta(hours=10)
        self.assertEqual(icalendar.deltaToOffset(delta), "+1000")

        # New York
        delta = datetime.timedelta(hours=-5)
        self.assertEqual(icalendar.deltaToOffset(delta), "-0500")

        # Adelaide (see https://github.com/py-vobject/vobject/pull/12)
        delta = datetime.timedelta(hours=9, minutes=30)
        self.assertEqual(icalendar.deltaToOffset(delta), "+0930")

    def test_delta_to_offset_seconds(self):
        """UTC offsets with seconds keep them, and impossible ones raise (#223)."""
        cases = [(1234, "+002034"), (-2670, "-004430"), (-1, "-000001"), (3600, "+0100"), (0, "+0000")]
        for seconds, expected in cases:
            self.assertEqual(icalendar.deltaToOffset(datetime.timedelta(seconds=seconds)), expected)
        for bad in (datetime.timedelta(days=1), datetime.timedelta(microseconds=-1)):
            self.assertRaises(ValueError, icalendar.deltaToOffset, bad)

    def test_vtimezone_creation(self):
        """
        Test timezones
        """
        tzs = dateutil.tz.tzical("test_files/timezones.ics")
        pacific = icalendar.TimezoneComponent(tzs.get('US/Pacific'))
        self.assertEqual(
            str(pacific),
            "<VTIMEZONE | <TZID{}[]US/Pacific>>"
        )
        santiago = icalendar.TimezoneComponent(tzs.get('Santiago'))
        self.assertEqual(
            str(santiago),
            "<VTIMEZONE | <TZID{}[]Santiago>>"
        )
        for year in range(2001, 2010):
            for month in (2, 9):
                dt = datetime.datetime(year, month, 15,
                                       tzinfo=tzs.get('Santiago'))
                self.assertTrue(dt.replace(tzinfo=tzs.get('Santiago')), dt)

    @staticmethod
    def test_timezone_serializing():
        """
        Serializing with timezones test
        """
        tzs = dateutil.tz.tzical("test_files/timezones.ics")
        pacific = tzs.get('US/Pacific')
        cal = base.Component('VCALENDAR')
        cal.setBehavior(icalendar.VCalendar2_0)
        ev = cal.add('vevent')
        ev.add('dtstart').value = datetime.datetime(2005, 10, 12, 9,
                                                    tzinfo=pacific)
        evruleset = rruleset()
        evruleset.rrule(rrule(WEEKLY, interval=2, byweekday=[2,4],
                              until=datetime.datetime(2005, 12, 15, 9)))
        evruleset.rrule(rrule(MONTHLY, bymonthday=[-1,-5]))
        evruleset.exdate(datetime.datetime(2005, 10, 14, 9, tzinfo=pacific))
        ev.rruleset = evruleset
        ev.add('duration').value = datetime.timedelta(hours=1)

        apple = tzs.get('America/Montreal')
        ev.dtstart.value = datetime.datetime(2005, 10, 12, 9, tzinfo=apple)

    def test_pytz_timezone_serializing(self):
        """
        Serializing with timezones from pytz test
        """
        try:
            import pytz
        except ImportError:
            return self.skipTest("pytz not installed")  # NOQA

        # Avoid conflicting cached tzinfo from other tests
        def unregister_tzid(tzid):
            """Clear tzid from icalendar TZID registry"""
            if icalendar.getTzid(tzid, False):
                icalendar.registerTzid(tzid, None)

        unregister_tzid('US/Eastern')
        eastern = pytz.timezone('US/Eastern')
        cal = base.Component('VCALENDAR')
        cal.setBehavior(icalendar.VCalendar2_0)
        ev = cal.add('vevent')
        ev.add('dtstart').value = eastern.localize(
            datetime.datetime(2008, 10, 12, 9))
        serialized = cal.serialize()

        expected_vtimezone = get_test_file("tz_us_eastern.ics")
        self.assertIn(
            expected_vtimezone.replace('\r\n', '\n'),
            serialized.replace('\r\n', '\n')
        )

        # Exhaustively test all zones (just looking for no errors)
        for tzname in pytz.all_timezones:
            unregister_tzid(tzname)
            tz = icalendar.TimezoneComponent(tzinfo=pytz.timezone(tzname))
            tz.serialize()

    def test_freeBusy(self):
        """
        Test freebusy components
        """
        test_cal = get_test_file("freebusy.ics")

        vfb = base.newFromBehavior('VFREEBUSY')
        vfb.add('uid').value = 'test'
        vfb.add('dtstamp').value = datetime.datetime(2006, 2, 15, 0, tzinfo=utc)
        vfb.add('dtstart').value = datetime.datetime(2006, 2, 16, 1, tzinfo=utc)
        vfb.add('dtend').value   = vfb.dtstart.value + two_hours
        vfb.add('freebusy').value = [(vfb.dtstart.value, two_hours / 2)]
        vfb.add('freebusy').value = [(vfb.dtstart.value, vfb.dtend.value)]

        self.assertEqual(
            vfb.serialize().replace('\r\n', '\n'),
            test_cal.replace('\r\n', '\n')
        )

    def test_availablity(self):
        """
        Test availability components
        """
        test_cal = get_test_file("availablity.ics")

        vcal = base.newFromBehavior('VAVAILABILITY')
        vcal.add('uid').value = 'test'
        vcal.add('dtstamp').value = datetime.datetime(2006, 2, 15, 0, tzinfo=utc)
        vcal.add('dtstart').value = datetime.datetime(2006, 2, 16, 0, tzinfo=utc)
        vcal.add('dtend').value   = datetime.datetime(2006, 2, 17, 0, tzinfo=utc)
        vcal.add('busytype').value = "BUSY"

        av = base.newFromBehavior('AVAILABLE')
        av.add('uid').value = 'test1'
        av.add('dtstamp').value = datetime.datetime(2006, 2, 15, 0, tzinfo=utc)
        av.add('dtstart').value = datetime.datetime(2006, 2, 16, 9, tzinfo=utc)
        av.add('dtend').value   = datetime.datetime(2006, 2, 16, 12, tzinfo=utc)
        av.add('summary').value = "Available in the morning"

        vcal.add(av)

        self.assertEqual(
            vcal.serialize().replace('\r\n', '\n'),
            test_cal.replace('\r\n', '\n')
        )

    def test_recurrence(self):
        """
        Ensure date valued UNTILs in rrules are in a reasonable timezone,
        and include that day (12/28 in this test)
        """
        test_file = get_test_file("recurrence.ics")
        cal = base.readOne(test_file)
        dates = list(cal.vevent.getrruleset())
        self.assertEqual(
            dates[0],
            datetime.datetime(2006, 1, 26, 23, 0, tzinfo=tzutc())
        )
        self.assertEqual(
            dates[1],
            datetime.datetime(2006, 2, 23, 23, 0, tzinfo=tzutc())
        )
        self.assertEqual(
            dates[-1],
            datetime.datetime(2006, 12, 28, 23, 0, tzinfo=tzutc())
        )

    def test_set_rruleset_with_ordinal_byday(self):
        """
        An ordinal BYDAY, such as the first Monday of the month, is written
        as "1MO".  Setting the rruleset used to raise TypeError (#253).
        """
        cases = [
            ("FREQ=MONTHLY;COUNT=3;BYDAY=1MO", "FREQ=MONTHLY;COUNT=3;BYDAY=1MO"),
            ("FREQ=MONTHLY;COUNT=3;BYDAY=-1FR", "FREQ=MONTHLY;COUNT=3;BYDAY=-1FR"),
            ("FREQ=YEARLY;COUNT=3;BYMONTH=11;BYDAY=4TH", "FREQ=YEARLY;COUNT=3;BYDAY=4TH;BYMONTH=11"),
            ("FREQ=MONTHLY;COUNT=4;BYDAY=MO,2TU", "FREQ=MONTHLY;COUNT=4;BYDAY=MO,2TU"),
        ]
        for rule, expected in cases:
            vevent = icalendar.RecurringComponent(name='VEVENT')
            vevent.add('dtstart').value = datetime.datetime(2024, 1, 1, 9)
            vevent.add('rrule').value = rule
            before = vevent.rruleset
            vevent.rruleset = before
            # the parts' order isn't significant, and differs on Python 2.7
            parts = vevent.rrule.value.split(';')
            self.assertEqual(parts[0], expected.split(';')[0])
            self.assertEqual(sorted(parts), sorted(expected.split(';')))
            self.assertEqual(list(vevent.rruleset), list(before))

    def test_set_rruleset_built_in_code_with_ordinal_byday(self):
        """
        The last Friday of the month, built with dateutil, is written as
        "-1FR" (#253).
        """
        dtstart = datetime.datetime(2024, 1, 1, 9)
        rules = rruleset()
        rules.rrule(rrule(MONTHLY, byweekday=rrule_module.FR(-1), count=3, dtstart=dtstart))
        vevent = icalendar.RecurringComponent(name='VEVENT')
        vevent.add('dtstart').value = dtstart
        vevent.rruleset = rules
        self.assertEqual(vevent.rrule.value, "FREQ=MONTHLY;COUNT=3;BYDAY=-1FR")
        self.assertEqual(list(vevent.rruleset), [
            datetime.datetime(2024, 1, 26, 9),
            datetime.datetime(2024, 2, 23, 9),
            datetime.datetime(2024, 3, 29, 9),
        ])

    def test_set_rruleset_keeps_time_parts(self):
        """
        BYHOUR, BYMINUTE and BYSECOND are written when setting the rruleset
        (#268); those dateutil fills in from DTSTART are left out.
        """
        cases = [
            ("FREQ=DAILY;COUNT=4;BYHOUR=9,17", "FREQ=DAILY;COUNT=4;BYHOUR=9,17"),
            ("FREQ=HOURLY;INTERVAL=3;COUNT=3;BYMINUTE=15",
             "FREQ=HOURLY;INTERVAL=3;COUNT=3;BYMINUTE=15"),
            ("FREQ=MINUTELY;COUNT=3;BYSECOND=0,30", "FREQ=MINUTELY;COUNT=3;BYSECOND=0,30"),
            ("FREQ=WEEKLY;COUNT=4;BYDAY=MO;BYHOUR=8,12;BYMINUTE=30",
             "FREQ=WEEKLY;COUNT=4;BYHOUR=8,12;BYMINUTE=30"),
            ("FREQ=DAILY;COUNT=3", "FREQ=DAILY;COUNT=3"),
            ("FREQ=DAILY;COUNT=3;BYHOUR=10;BYMINUTE=0", "FREQ=DAILY;COUNT=3"),
            ("FREQ=HOURLY;COUNT=3", "FREQ=HOURLY;COUNT=3"),
        ]
        for rule, expected in cases:
            vevent = icalendar.RecurringComponent(name='VEVENT')
            vevent.add('dtstart').value = datetime.datetime(2024, 1, 1, 10)
            vevent.add('rrule').value = rule
            before = vevent.rruleset
            vevent.rruleset = before
            # the parts' order isn't significant, and differs on Python 2.7
            parts = vevent.rrule.value.split(';')
            self.assertEqual(parts[0], expected.split(';')[0])
            self.assertEqual(sorted(parts), sorted(expected.split(';')))
            self.assertEqual(list(vevent.rruleset), list(before))

        vevent = icalendar.RecurringComponent(name='VEVENT')
        vevent.add('dtstart').value = datetime.date(2024, 1, 1)
        vevent.add('rrule').value = "FREQ=DAILY;COUNT=3"
        vevent.rruleset = vevent.rruleset
        self.assertEqual(vevent.rrule.value, "FREQ=DAILY;COUNT=3")

    def test_get_rruleset_whatever_the_time_of_day(self):
        """
        getrruleset() used to check BYHOUR and BYMINUTE against the current
        time when reading UNTIL, so these failed at some times of day (#269).
        The two-hourly rules are reachable from opposite hours, so without
        the fix one of them always fails.
        """
        utc = tzutc()
        cases = [
            ("20260105T080000", "FREQ=HOURLY;INTERVAL=2;BYHOUR=8,10,12;COUNT=3",
             [datetime.datetime(2026, 1, 5, h) for h in (8, 10, 12)]),
            ("20260105T090000", "FREQ=HOURLY;INTERVAL=2;BYHOUR=9,11,13;COUNT=3",
             [datetime.datetime(2026, 1, 5, h) for h in (9, 11, 13)]),
            ("20260105T080000Z",
             "FREQ=HOURLY;INTERVAL=2;BYHOUR=8,10,12;UNTIL=20260105T120000Z",
             [datetime.datetime(2026, 1, 5, h, tzinfo=utc) for h in (8, 10, 12)]),
            ("20260105T090000Z",
             "FREQ=HOURLY;INTERVAL=2;BYHOUR=9,11,13;UNTIL=20260105T130000Z",
             [datetime.datetime(2026, 1, 5, h, tzinfo=utc) for h in (9, 11, 13)]),
            ("20260105T090000",
             "FREQ=MINUTELY;INTERVAL=15;BYMINUTE=0,15,30,45;COUNT=4",
             [datetime.datetime(2026, 1, 5, 9, m) for m in (0, 15, 30, 45)]),
        ]
        for dtstart, rule, expected in cases:
            text = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//x//EN\r\n"
                    "BEGIN:VEVENT\r\nUID:1\r\nDTSTAMP:20260101T000000Z\r\n"
                    "DTSTART:" + dtstart + "\r\nRRULE:" + rule + "\r\n"
                    "END:VEVENT\r\nEND:VCALENDAR\r\n")
            vevent = base.readOne(text).vevent
            self.assertEqual(list(vevent.getrruleset()), expected)

    def test_recurring_component(self):
        """
        Test recurring events
        """
        vevent = RecurringComponent(name='VEVENT')

        # init
        self.assertTrue(vevent.isNative)

        # rruleset should be None at this point.
        # No rules have been passed or created.
        self.assertEqual(vevent.rruleset, None)

        # Now add start and rule for recurring event
        vevent.add('dtstart').value = datetime.datetime(2005, 1, 19, 9)
        vevent.add('rrule').value =u"FREQ=WEEKLY;COUNT=2;INTERVAL=2;BYDAY=TU,TH"
        self.assertEqual(
            list(vevent.rruleset),
            [datetime.datetime(2005, 1, 20, 9, 0), datetime.datetime(2005, 2, 1, 9, 0)]
        )
        self.assertEqual(
            list(vevent.getrruleset(addRDate=True)),
            [datetime.datetime(2005, 1, 19, 9, 0), datetime.datetime(2005, 1, 20, 9, 0)]
        )

        # Also note that dateutil will expand all-day events (datetime.date values)
        # to datetime.datetime value with time 0 and no timezone.
        vevent.dtstart.value = datetime.date(2005,3,18)
        self.assertEqual(
            list(vevent.rruleset),
            [datetime.datetime(2005, 3, 29, 0, 0), datetime.datetime(2005, 3, 31, 0, 0)]
        )
        self.assertEqual(
            list(vevent.getrruleset(True)),
            [datetime.datetime(2005, 3, 18, 0, 0), datetime.datetime(2005, 3, 29, 0, 0)]
        )

    def test_recurrence_without_tz(self):
        """
        Test recurring vevent missing any time zone definitions.
        """
        test_file = get_test_file("recurrence-without-tz.ics")
        cal = base.readOne(test_file)
        dates = list(cal.vevent.getrruleset())
        self.assertEqual(dates[0], datetime.datetime(2013, 1, 17, 0, 0))
        self.assertEqual(dates[1], datetime.datetime(2013, 1, 24, 0, 0))
        self.assertEqual(dates[-1], datetime.datetime(2013, 3, 28, 0, 0))

    def test_recurrence_offset_naive(self):
        """
        Ensure recurring vevent missing some time zone definitions is
        parsing. See isseu #75.
        """
        test_file = get_test_file("recurrence-offset-naive.ics")
        cal = base.readOne(test_file)
        dates = list(cal.vevent.getrruleset())
        self.assertEqual(dates[0], datetime.datetime(2013, 1, 17, 0, 0))
        self.assertEqual(dates[1], datetime.datetime(2013, 1, 24, 0, 0))
        self.assertEqual(dates[-1], datetime.datetime(2013, 3, 28, 0, 0))

    def test_recurrence_rdate_implicit_datetime_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
            + "VERSION:2.0\r\n" \
            + "PRODID:test\r\n" \
            + "BEGIN:VEVENT\r\n" \
            + "UID:test\r\n" \
            + "DTSTART:20000101T000000Z\r\n" \
            + "DTSTAMP:20000101T000000Z\r\n" \
            + "DURATION:PT1H\r\n" \
            + "RDATE:20000104T090000Z\r\n" \
            + "END:VEVENT\r\n" \
            + "END:VCALENDAR\r\n"
        cal = base.readOne(raw)
        rrs = cal.vevent.getrruleset()
        dates = list(rrs.xafter(dateutil.parser.parse("19700101T000000Z")))
        self.assertEqual(len(dates), 1)
        self.assertEqual(dates[0], dateutil.parser.parse("20000104T090000Z"))

    def test_serialize_rdate_implicit_datetime_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
            + "VERSION:2.0\r\n" \
            + "PRODID:test\r\n" \
            + "BEGIN:VEVENT\r\n" \
            + "UID:test\r\n" \
            + "DTSTART:20000101T000000Z\r\n" \
            + "DTSTAMP:20000101T000000Z\r\n" \
            + "DURATION:PT1H\r\n" \
            + "RDATE:20000104T090000Z\r\n" \
            + "END:VEVENT\r\n" \
            + "END:VCALENDAR\r\n"
        cal = base.readOne(raw)
        serialized = cal.serialize()
        self.assertIn("RDATE:20000104T090000Z", serialized)

    def test_recurrence_rdate_bad_implicit_datetime_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
            + "VERSION:2.0\r\n" \
            + "PRODID:test\r\n" \
            + "BEGIN:VEVENT\r\n" \
            + "UID:test\r\n" \
            + "DTSTART:20000101T000000Z\r\n" \
            + "DTSTAMP:20000101T000000Z\r\n" \
            + "DURATION:PT1H\r\n" \
            + "RDATE:bogus\r\n" \
            + "END:VEVENT\r\n" \
            + "END:VCALENDAR\r\n"
        with self.assertRaises(base.ParseError):
            base.readOne(raw)

    def test_recurrence_rate_explicit_datetime_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
            + "VERSION:2.0\r\n" \
            + "PRODID:test\r\n" \
            + "BEGIN:VEVENT\r\n" \
            + "UID:test\r\n" \
            + "DTSTART:20000101T000000Z\r\n" \
            + "DTSTAMP:20000101T000000Z\r\n" \
            + "DURATION:PT1H\r\n" \
            + "RDATE;VALUE=DATE-TIME:20000104T090000Z\r\n" \
            + "END:VEVENT\r\n" \
            + "END:VCALENDAR\r\n"
        cal = base.readOne(raw)
        rrs = cal.vevent.getrruleset()
        dates = list(rrs.xafter(dateutil.parser.parse("19700101T000000Z")))
        self.assertEqual(len(dates), 1)
        self.assertEqual(dates[0], dateutil.parser.parse("20000104T090000Z"))

    def test_recurrence_rdate_bad_explicit_datetime_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
              + "VERSION:2.0\r\n" \
              + "PRODID:test\r\n" \
              + "BEGIN:VEVENT\r\n" \
              + "UID:test\r\n" \
              + "DTSTART:20000101T000000Z\r\n" \
              + "DTSTAMP:20000101T000000Z\r\n" \
              + "DURATION:PT1H\r\n" \
              + "RDATE;VALUE=DATE-TIME:bogus\r\n" \
              + "END:VEVENT\r\n" \
              + "END:VCALENDAR\r\n"
        with self.assertRaises(base.ParseError):
            base.readOne(raw)

    def test_recurrence_rdate_explicit_date_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
            + "VERSION:2.0\r\n" \
            + "PRODID:test\r\n" \
            + "BEGIN:VEVENT\r\n" \
            + "UID:test\r\n" \
            + "DTSTART:20000101T000000Z\r\n" \
            + "DTSTAMP:20000101T000000Z\r\n" \
            + "DURATION:PT1H\r\n" \
            + "RDATE;VALUE=DATE:20000104\r\n" \
            + "END:VEVENT\r\n" \
            + "END:VCALENDAR\r\n"
        cal = base.readOne(raw)
        rrs = cal.vevent.getrruleset()
        # DTSTART is in UTC, so the RDATE takes its time of day and time zone.
        utc = tzutc()
        dates = list(rrs.xafter(datetime.datetime(1970, 1, 1, tzinfo=utc)))
        self.assertEqual(dates, [datetime.datetime(2000, 1, 4, tzinfo=utc)])

    NEW_YORK_VTIMEZONE = (
        "BEGIN:VTIMEZONE\r\n"
        "TZID:America/New_York\r\n"
        "BEGIN:STANDARD\r\n"
        "DTSTART:19671029T020000\r\n"
        "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=11\r\n"
        "TZOFFSETFROM:-0400\r\n"
        "TZOFFSETTO:-0500\r\n"
        "TZNAME:EST\r\n"
        "END:STANDARD\r\n"
        "BEGIN:DAYLIGHT\r\n"
        "DTSTART:19870405T020000\r\n"
        "RRULE:FREQ=YEARLY;BYDAY=2SU;BYMONTH=3\r\n"
        "TZOFFSETFROM:-0500\r\n"
        "TZOFFSETTO:-0400\r\n"
        "TZNAME:EDT\r\n"
        "END:DAYLIGHT\r\n"
        "END:VTIMEZONE\r\n"
    )

    def _new_york_weekly_event(self, date_property, vtimezone=True):
        """A weekly 09:00 America/New_York event that starts before and runs past the DST change."""
        return (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:test\r\n" + (self.NEW_YORK_VTIMEZONE if vtimezone else "") + "BEGIN:VEVENT\r\n"
            "UID:test\r\n"
            "DTSTART;TZID=America/New_York:20260107T090000\r\n"
            "DTSTAMP:20260101T000000Z\r\n"
            "RRULE:FREQ=WEEKLY;COUNT=30\r\n" + date_property + "\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )

    def test_recurrence_exdate_date_value_with_datetime_dtstart(self):
        """
        An EXDATE given as a DATE excludes the occurrence on that day when
        DTSTART is a DATE-TIME (#68).
        """
        raw = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:test\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:test\r\n"
            "DTSTART:20160427T160000Z\r\n"
            "DTSTAMP:20160529T080325Z\r\n"
            "EXDATE;VALUE=DATE:20160504\r\n"
            "EXDATE;VALUE=DATE:20160608\r\n"
            "RRULE:FREQ=WEEKLY;UNTIL=20160615T160000Z;BYDAY=WE\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        utc = tzutc()
        expected = [datetime.datetime(2016, m, d, 16, tzinfo=utc)
                    for m, d in ((4, 27), (5, 11), (5, 18), (5, 25), (6, 1), (6, 15))]
        cal = base.readOne(raw)
        self.assertEqual(list(cal.vevent.getrruleset()), expected)
        # Floating DTSTART: the excluded days are dropped as well.
        cal = base.readOne(raw.replace("DTSTART:20160427T160000Z", "DTSTART:20160427T160000"))
        self.assertEqual(list(cal.vevent.getrruleset()), [dt.replace(tzinfo=None) for dt in expected])

    def test_recurrence_exdate_date_value_across_dst(self):
        """
        A DATE-valued EXDATE removes the occurrence on that day in a named
        time zone, also after the UTC offset has changed for DST (#68).
        """
        for vtimezone in (True, False):
            cal = base.readOne(self._new_york_weekly_event("EXDATE;VALUE=DATE:20260708", vtimezone))
            days = [dt.date() for dt in cal.vevent.getrruleset()]
            self.assertEqual(len(days), 29)
            self.assertNotIn(datetime.date(2026, 7, 8), days)
            self.assertIn(datetime.date(2026, 7, 1), days)
            self.assertIn(datetime.date(2026, 7, 15), days)
            self.assertTrue(all(dt.hour == 9 for dt in cal.vevent.getrruleset()))

    def test_recurrence_rdate_date_value_with_datetime_dtstart(self):
        """
        A DATE-valued RDATE adds an occurrence on that day at DTSTART's time
        of day when DTSTART is a DATE-TIME with a time zone.
        """
        for vtimezone in (True, False):
            cal = base.readOne(self._new_york_weekly_event("RDATE;VALUE=DATE:20260710", vtimezone))
            occurrences = list(cal.vevent.getrruleset())
            self.assertEqual(len(occurrences), 31)
            added = [dt for dt in occurrences if dt.date() == datetime.date(2026, 7, 10)]
            self.assertEqual(len(added), 1)
            self.assertEqual((added[0].hour, added[0].minute), (9, 0))
            self.assertEqual(added[0].utcoffset(), datetime.timedelta(hours=-4))
            self.assertEqual(occurrences, sorted(occurrences))

    def test_recurrence_rdate_date_value_with_floating_datetime_dtstart(self):
        """A DATE-valued RDATE takes DTSTART's time of day when DTSTART is floating too."""
        raw = self._new_york_weekly_event("RDATE;VALUE=DATE:20260710", vtimezone=False).replace(
            "DTSTART;TZID=America/New_York:", "DTSTART:")
        occurrences = list(base.readOne(raw).vevent.getrruleset())
        self.assertIn(datetime.datetime(2026, 7, 10, 9, 0), occurrences)

    def test_recurrence_rdate_date_value_with_date_dtstart(self):
        """With an all-day DTSTART a DATE-valued RDATE stays a midnight occurrence."""
        raw = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:test\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:test\r\n"
            "DTSTART;VALUE=DATE:20260105\r\n"
            "DTSTAMP:20260101T000000Z\r\n"
            "RRULE:FREQ=DAILY;COUNT=2\r\n"
            "RDATE;VALUE=DATE:20260110\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        occurrences = list(base.readOne(raw).vevent.getrruleset())
        self.assertEqual(occurrences, [datetime.datetime(2026, 1, d) for d in (5, 6, 10)])

    def test_recurrence_empty_rdate_and_exdate(self):
        """
        An empty RDATE or EXDATE line adds nothing.  It used to make
        getrruleset() raise IndexError.
        """
        for name in (u"RDATE", u"EXDATE"):
            raw = (
                u"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\n"
                u"BEGIN:VEVENT\r\nUID:test\r\nDTSTAMP:20260101T000000Z\r\n"
                u"DTSTART:20260101T090000\r\nRRULE:FREQ=DAILY;COUNT=2\r\n"
                + name + u":\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
            )
            event = base.readOne(raw).vevent
            self.assertEqual(
                list(event.getrruleset()),
                [datetime.datetime(2026, 1, 1, 9), datetime.datetime(2026, 1, 2, 9)],
                name,
            )

    def test_recurrence_datetime_exdate_with_other_time_zone(self):
        """
        A DATE-TIME EXDATE is matched to DTSTART's time zone handling, as
        UNTIL is: a floating EXDATE takes DTSTART's time zone, and a zoned
        one is read as floating for a DATE or floating DTSTART (#224).
        These used to raise TypeError when iterated.
        """
        vtimezone = (
            u"BEGIN:VTIMEZONE\r\nTZID:America/New_York\r\nBEGIN:STANDARD\r\nDTSTART:20071104T020000\r\n"
            u"RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU\r\nTZOFFSETFROM:-0400\r\nTZOFFSETTO:-0500\r\nEND:STANDARD\r\n"
            u"BEGIN:DAYLIGHT\r\nDTSTART:20070311T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU\r\n"
            u"TZOFFSETFROM:-0500\r\nTZOFFSETTO:-0400\r\nEND:DAYLIGHT\r\nEND:VTIMEZONE\r\n"
        )
        cases = [
            (u"DTSTART;VALUE=DATE:20260107", u"EXDATE:20260114T000000Z"),  # Google all-day events
            (u"DTSTART;TZID=America/New_York:20260107T090000", u"EXDATE:20260114T090000"),
            (u"DTSTART:20260107T090000", u"EXDATE:20260114T090000Z"),
        ]
        for dtstart, exdate in cases:
            raw = (
                u"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\n" + vtimezone
                + u"BEGIN:VEVENT\r\nUID:test\r\nDTSTAMP:20260101T000000Z\r\n" + dtstart
                + u"\r\nRRULE:FREQ=WEEKLY;COUNT=4\r\n" + exdate + u"\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
            )
            days = [dt.date() for dt in base.readOne(raw).vevent.getrruleset()]
            self.assertEqual(len(days), 3, dtstart)
            self.assertNotIn(datetime.date(2026, 1, 14), days)

    def test_recurrence_rdate_bad_explicit_date_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
              + "VERSION:2.0\r\n" \
              + "PRODID:test\r\n" \
              + "BEGIN:VEVENT\r\n" \
              + "UID:test\r\n" \
              + "DTSTART:20000101T000000Z\r\n" \
              + "DTSTAMP:20000101T000000Z\r\n" \
              + "DURATION:PT1H\r\n" \
              + "RDATE;VALUE=DATE:bogus\r\n" \
              + "END:VEVENT\r\n" \
              + "END:VCALENDAR\r\n"
        with self.assertRaises(base.ParseError):
            base.readOne(raw)

    def test_recurrence_rdate_period_datetimes_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
              + "VERSION:2.0\r\n" \
              + "PRODID:test\r\n" \
              + "BEGIN:VEVENT\r\n" \
              + "UID:test\r\n" \
              + "DTSTART:20000101T000000Z\r\n" \
              + "DTSTAMP:20000101T000000Z\r\n" \
              + "DURATION:PT1H\r\n" \
              + "RDATE;VALUE=PERIOD:20000104T090000Z/20000104T110000Z\r\n" \
              + "END:VEVENT\r\n" \
              + "END:VCALENDAR\r\n"
        cal = base.readOne(raw)
        rrs = cal.vevent.getrruleset()
        dates = list(rrs.xafter(dateutil.parser.parse("19700101T000000Z")))
        self.assertEqual(len(dates), 1)
        self.assertEqual(dates[0], dateutil.parser.parse("20000104T090000Z"))

    def test_recurrence_rdate_several_periods(self):
        """Every period in a multi-value RDATE is an occurrence, not just the first (#220)."""
        raw = (
            u"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\nBEGIN:VEVENT\r\nUID:test\r\n"
            u"DTSTAMP:20260101T000000Z\r\nDTSTART:20260101T090000Z\r\nRRULE:FREQ=DAILY;COUNT=1\r\n"
            u"RDATE;VALUE=PERIOD:20260102T090000Z/PT45M,20260103T090000Z/20260103T110000Z\r\n"
            u"END:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        dates = list(base.readOne(raw).vevent.getrruleset())
        self.assertEqual([d.day for d in dates], [1, 2, 3])
        self.assertEqual(dates[2], dateutil.parser.parse("20260103T090000Z"))

    def test_recurrence_rdate_period_datetime_duration_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
              + "VERSION:2.0\r\n" \
              + "PRODID:test\r\n" \
              + "BEGIN:VEVENT\r\n" \
              + "UID:test\r\n" \
              + "DTSTART:20000101T000000Z\r\n" \
              + "DTSTAMP:20000101T000000Z\r\n" \
              + "DURATION:PT1H\r\n" \
              + "RDATE;VALUE=PERIOD:20000104T090000Z/PT3H\r\n" \
              + "END:VEVENT\r\n" \
              + "END:VCALENDAR\r\n"
        cal = base.readOne(raw)
        rrs = cal.vevent.getrruleset()
        dates = list(rrs.xafter(dateutil.parser.parse("19700101T000000Z")))
        self.assertEqual(len(dates), 1)
        self.assertEqual(dates[0], dateutil.parser.parse("20000104T090000Z"))

    def test_recurrence_rdate_bad_explicit_period_value(self):
        raw = "BEGIN:VCALENDAR\r\n" \
              + "VERSION:2.0\r\n" \
              + "PRODID:test\r\n" \
              + "BEGIN:VEVENT\r\n" \
              + "UID:test\r\n" \
              + "DTSTART:20000101T000000Z\r\n" \
              + "DTSTAMP:20000101T000000Z\r\n" \
              + "DURATION:PT1H\r\n" \
              + "RDATE;VALUE=PERIOD:bogus\r\n" \
              + "END:VEVENT\r\n" \
              + "END:VCALENDAR\r\n"
        with self.assertRaises(base.ParseError):
            base.readOne(raw)

    def test_issue50(self):
        """
        Ensure leading spaces in a DATE-TIME value are ignored when not in
        strict mode.

        See https://github.com/py-vobject/vobject/issues/50
        """
        test_file = get_test_file("vobject_0050.ics")
        cal = base.readOne(test_file)
        self.assertEqual(datetime.datetime(2024, 8, 12, 22, 30, tzinfo=tzutc()), cal.vevent.dtend.value)

    def test_nested_begin_depth(self):
        """
        Catch deeply nested BEGIN and raise ParseError rather than
        exceeding interpreter recursion limit.

        Reported by: oc-8a8a9d
        """
        depth = 200
        deep_ical = ("".join("BEGIN:X\r\n" for _ in range(depth))
            + "FN:test\r\n"
            + "".join("END:X\r\n" for _ in range(depth)))
        obj = None

        default_recursion_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(150)
        try:
            # Vector 1: default readOne (transform=True)
            with self.assertRaises(ParseError):
                obj = base.readOne(deep_ical)

            # Vector 2: serialize()
            if obj:
                with self.assertRaises(ParseError):
                    obj.serialize()

        finally:
            sys.setrecursionlimit(default_recursion_limit)

    def test_vtimezone_without_observances(self):
        """
        A VTIMEZONE holding only a TZID, without any STANDARD or DAYLIGHT
        observance, must not make the whole calendar unparseable.
        """
        test_file = get_test_file("vtimezone_without_observances.ics")
        cal = base.readOne(test_file)
        self.assertIsNone(cal.vtimezone.tzinfo)
        self.assertEqual(cal.vevent.summary.value, "Busy")

    def test_vtimezone_without_observances_tzid_lookup(self):
        """
        The TZID of a VTIMEZONE without observances is resolved by name.
        """
        try:
            import pytz  # NOQA
        except ImportError:
            return self.skipTest("pytz not installed")  # NOQA

        test_file = get_test_file("vtimezone_without_observances.ics")
        cal = base.readOne(test_file)
        self.assertEqual(
            cal.vevent.dtstart.value.astimezone(tzutc()),
            datetime.datetime(2026, 12, 7, 12, 0, tzinfo=tzutc()))
        self.assertEqual(
            cal.vevent.dtend.value.astimezone(tzutc()),
            datetime.datetime(2026, 12, 7, 13, 0, tzinfo=tzutc()))

    def test_unescaped_comma_in_text_property(self):
        """
        Outlook doesn't escape commas in text values; a comma in a
        single-valued property such as DESCRIPTION is part of the value (#128).
        """
        cal = base.readOne(
            u"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Microsoft Corporation//Outlook MIMEDIR//EN\r\n"
            u"BEGIN:VEVENT\r\nUID:x\r\nDTSTART:20240101T100000Z\r\n"
            u"SUMMARY:Lunch, then meeting\r\n"
            u"DESCRIPTION:Hi Laurent,\\nYou have been requested to meet\r\n"
            u"CATEGORIES:a,b\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        self.assertEqual(cal.vevent.summary.value, u"Lunch, then meeting")
        self.assertEqual(cal.vevent.description.value, u"Hi Laurent,\nYou have been requested to meet")
        self.assertEqual(cal.vevent.categories.value, [u"a", u"b"])


class TestValueTypes(unittest.TestCase):
    """
    Values whose VALUE parameter isn't TEXT are read and written as they are (#169).
    """

    @staticmethod
    def _calendar(*lines):
        return (
            u"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\n"
            u"BEGIN:VEVENT\r\nUID:x\r\nDTSTAMP:20261128T160000Z\r\nDTSTART:20261128T173000Z\r\nSUMMARY:t\r\n"
            + u"".join(line + u"\r\n" for line in lines)
            + u"END:VEVENT\r\nEND:VCALENDAR\r\n"
        )

    @staticmethod
    def _unfolded(text):
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        return text.replace(u"\r\n ", u"").split(u"\r\n")

    def test_apple_structured_location_round_trips(self):
        line = (
            u"X-APPLE-STRUCTURED-LOCATION;VALUE=URI;X-APPLE-RADIUS=70.58;"
            u"X-TITLE=\"The Pelican Club, 55 St Mary's Place\":geo:52.952588,-1.145"
        )
        cal = base.readOne(self._calendar(line))
        self.assertEqual(cal.vevent.x_apple_structured_location.value, u"geo:52.952588,-1.145")
        self.assertIn(line, self._unfolded(cal.serialize()))

    def test_icalendar_non_text_value_verbatim(self):
        cases = [
            (u"X-LINK;VALUE=URI:https://example.com/?a=1,2;b=3", u"https://example.com/?a=1,2;b=3"),
            (u"X-LINK;VALUE=uri:http://x/a\\b", u"http://x/a\\b"),
            (u"X-WHEN;VALUE=DATE-TIME:20261128T173000Z", u"20261128T173000Z"),
        ]
        for line, value in cases:
            cal = base.readOne(self._calendar(line))
            name = line.split(u";")[0].lower()
            self.assertEqual(cal.vevent.contents[name][0].value, value)
            self.assertIn(line, self._unfolded(cal.serialize()))

    def test_icalendar_text_still_escaped(self):
        for value_param in (u"", u";VALUE=TEXT", u";VALUE=text"):
            line = u"X-NOTE" + value_param + u":a\\, b\\; c"
            cal = base.readOne(self._calendar(line))
            self.assertEqual(cal.vevent.x_note.value, u"a, b; c")
            self.assertIn(line, self._unfolded(cal.serialize()))

    def test_vcard_non_text_value_verbatim(self):
        cases = [
            (u"PHOTO;VALUE=uri:http://example.com/p.jpg?a=1,2", u"http://example.com/p.jpg?a=1,2"),
            (u"X-SOCIAL;VALUE=uri:https://x.example/a,b;c", u"https://x.example/a,b;c"),
        ]
        for version in (u"2.1", u"3.0"):
            for line, value in cases:
                card = base.readOne(
                    u"BEGIN:VCARD\r\nVERSION:" + version + u"\r\nFN:x\r\nN:x;;;;\r\n" + line + u"\r\nEND:VCARD\r\n"
                )
                self.assertEqual(card.contents[line.split(u";")[0].lower()][0].value, value)
                self.assertIn(line, self._unfolded(card.serialize()))

    def test_vcard_text_still_escaped(self):
        card = base.readOne(u"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:x\r\nN:x;;;;\r\nNOTE:a\\, b\r\nEND:VCARD\r\n")
        self.assertEqual(card.note.value, u"a, b")
        self.assertIn(u"NOTE:a\\, b", self._unfolded(card.serialize()))


class TestChangeTZ(unittest.TestCase):
    """
    Tests for change_tz.change_tz
    """
    class StubCal(object):
        class StubEvent(object):
            class Node(object):
                def __init__(self, value):
                    self.value = value

            def __init__(self, dtstart, dtend):
                self.dtstart = self.Node(dtstart)
                self.dtend = self.Node(dtend)

        def __init__(self, dates):
            """
            dates is a list of tuples (dtstart, dtend)
            """
            self.vevent_list = [self.StubEvent(*d) for d in dates]

    def test_change_tz(self):
        """
        Change the timezones of events in a component to a different
        timezone
        """

        # Setup - create a stub vevent list
        old_tz = dateutil.tz.gettz('UTC')  # 0:00
        new_tz = dateutil.tz.gettz('America/Chicago')  # -5:00

        dates = [
            (datetime.datetime(1999, 12, 31, 23, 59, 59, 0, tzinfo=old_tz),
             datetime.datetime(2000, 1, 1, 0, 0, 0, 0, tzinfo=old_tz)),
            (datetime.datetime(2010, 12, 31, 23, 59, 59, 0, tzinfo=old_tz),
             datetime.datetime(2011, 1, 2, 3, 0, 0, 0, tzinfo=old_tz))]

        cal = self.StubCal(dates)

        # Exercise - change the timezone
        change_tz(cal, new_tz, dateutil.tz.gettz('UTC'))

        # Test - that the tzs were converted correctly
        expected_new_dates = [
            (datetime.datetime(1999, 12, 31, 17, 59, 59, 0, tzinfo=new_tz),
             datetime.datetime(1999, 12, 31, 18, 0, 0, 0, tzinfo=new_tz)),
            (datetime.datetime(2010, 12, 31, 17, 59, 59, 0, tzinfo=new_tz),
             datetime.datetime(2011, 1, 1, 21, 0, 0, 0, tzinfo=new_tz))]

        for vevent, expected_datepair in zip(cal.vevent_list,
                                             expected_new_dates):
            self.assertEqual(vevent.dtstart.value, expected_datepair[0])
            self.assertEqual(vevent.dtend.value, expected_datepair[1])

    def test_change_tz_utc_only(self):
        """
        Change any UTC timezones of events in a component to a different
        timezone
        """

        # Setup - create a stub vevent list
        utc_tz = dateutil.tz.gettz('UTC')  # 0:00
        non_utc_tz = dateutil.tz.gettz('America/Santiago')  # -4:00
        new_tz = dateutil.tz.gettz('America/Chicago')  # -5:00

        dates = [
            (datetime.datetime(1999, 12, 31, 23, 59, 59, 0, tzinfo=utc_tz),
             datetime.datetime(2000, 1, 1, 0, 0, 0, 0, tzinfo=non_utc_tz))]

        cal = self.StubCal(dates)

        # Exercise - change the timezone passing utc_only=True
        change_tz(cal, new_tz, dateutil.tz.gettz('UTC'), utc_only=True)

        # Test - that only the utc item has changed
        expected_new_dates = [
            (datetime.datetime(1999, 12, 31, 17, 59, 59, 0, tzinfo=new_tz),
             dates[0][1])]

        for vevent, expected_datepair in zip(cal.vevent_list,
                                             expected_new_dates):
            self.assertEqual(vevent.dtstart.value, expected_datepair[0])
            self.assertEqual(vevent.dtend.value, expected_datepair[1])

    def test_change_tz_default(self):
        """
        Change the timezones of events in a component to a different
        timezone, passing a default timezone that is assumed when the events
        don't have one
        """

        # Setup - create a stub vevent list
        new_tz = dateutil.tz.gettz('America/Chicago')  # -5:00

        dates = [
            (datetime.datetime(1999, 12, 31, 23, 59, 59, 0, tzinfo=None),
             datetime.datetime(2000, 1, 1, 0, 0, 0, 0, tzinfo=None))]

        cal = self.StubCal(dates)

        # Exercise - change the timezone
        change_tz(cal, new_tz, dateutil.tz.gettz('UTC'))

        # Test - that the tzs were converted correctly
        expected_new_dates = [
            (datetime.datetime(1999, 12, 31, 17, 59, 59, 0, tzinfo=new_tz),
             datetime.datetime(1999, 12, 31, 18, 0, 0, 0, tzinfo=new_tz))]

        for vevent, expected_datepair in zip(cal.vevent_list,
                                             expected_new_dates):
            self.assertEqual(vevent.dtstart.value, expected_datepair[0])
            self.assertEqual(vevent.dtend.value, expected_datepair[1])


class TestCompatibility(unittest.TestCase):

    def test_radicale_0816(self):
        ics_str = get_test_file("radicale-0816.ics")
        vobjs = base.readComponents(ics_str, allowQP=True)
        for vo in vobjs:
            self.assertIsNotNone(vo)
        return

    def test_radicale_0827(self):
        ics_str = get_test_file("radicale-0827.ics")
        vobjs = base.readComponents(ics_str, allowQP=True)
        for vo in vobjs:
            self.assertIsNotNone(vo)
        return

    def test_radicale_1238_0(self):
        ics_str = get_test_file("radicale-1238-0.ics")
        vobjs = base.readComponents(ics_str, allowQP=True)
        for vo in vobjs:
            self.assertIsNotNone(vo)
        return

    def test_radicale_1238_1(self):
        ics_str = get_test_file("radicale-1238-1.ics")
        vobjs = base.readComponents(ics_str, allowQP=True)
        for vo in vobjs:
            self.assertIsNotNone(vo)
        return

    def test_radicale_1238_2(self):
        ics_str = get_test_file("radicale-1238-2.ics")
        vobjs = base.readComponents(ics_str, allowQP=True)
        for vo in vobjs:
            self.assertIsNotNone(vo)
        return

    def test_radicale_1238_3(self):
        ics_str = get_test_file("radicale-1238-3.ics")
        vobjs = base.readComponents(ics_str, allowQP=True)
        for vo in vobjs:
            self.assertIsNotNone(vo)
        return

    def test_radicale_1587(self):
        vcf_str = get_test_file("radicale-1587.vcf")
        vobjs = base.readComponents(vcf_str)
        for vo in vobjs:
            self.assertIsNotNone(vo)
            lines = vo.serialize().split("\r\n")
            for line in lines:
                if line.startswith("GEO"):
                    self.assertEqual(line, "GEO:37.386013;-122.082932")
        return

def _tzid_only_event(tzid, start):
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:test\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:test\r\n"
        "DTSTAMP:20260101T000000Z\r\n"
        "DTSTART;TZID={0}:{1}\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    ).format(tzid, start)


def _multidate_event(line):
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:test\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:test\r\n"
        "DTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20000101T090000Z\r\n"
        "{0}\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    ).format(line)


def _gettzinfo(component):
    # TimezoneComponent.gettzinfo on a parsed VTIMEZONE (a plain Component);
    # Python 2 needs the function behind the unbound method.
    gettzinfo = icalendar.TimezoneComponent.gettzinfo
    return getattr(gettzinfo, '__func__', gettzinfo)(component)


def _stored_vtimezone_tzinfo(serialized):
    """
    Return the tzinfo of the serialized VTIMEZONE only.

    Reading the whole calendar back could resolve the TZID through the
    process-wide TZID registry instead of the stored VTIMEZONE.
    """
    start = serialized.index("BEGIN:VTIMEZONE")
    end = serialized.index("END:VTIMEZONE") + len("END:VTIMEZONE")
    return _gettzinfo(base.readOne(serialized[start:end]))


# Israel 2024-2027: DST starts on the last Friday of March at 02:00 local
# time. 2027-03-26 02:00 at +02:00 is 2027-03-26 00:00 UTC, the UNTIL below.
until_east_of_utc = (
    "BEGIN:VTIMEZONE\r\n"
    "TZID:Test/UntilEast\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:20231027T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10\r\n"
    "TZOFFSETFROM:+0300\r\n"
    "TZOFFSETTO:+0200\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:20240329T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=-1FR;BYMONTH=3;UNTIL=20270326T000000Z\r\n"
    "TZOFFSETFROM:+0200\r\n"
    "TZOFFSETTO:+0300\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
)

# US 1987-2006: DST ends on the last Sunday of October at 02:00 local time.
# 2006-10-29 02:00 at -05:00 is 2006-10-29 07:00 UTC, the UNTIL below.
until_west_of_utc = (
    "BEGIN:VTIMEZONE\r\n"
    "TZID:Test/UntilWest\r\n"
    "BEGIN:STANDARD\r\n"
    "DTSTART:19871025T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10;UNTIL=20061029T070000Z\r\n"
    "TZOFFSETFROM:-0500\r\n"
    "TZOFFSETTO:-0600\r\n"
    "END:STANDARD\r\n"
    "BEGIN:DAYLIGHT\r\n"
    "DTSTART:19870405T020000\r\n"
    "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=4;UNTIL=20060402T080000Z\r\n"
    "TZOFFSETFROM:-0600\r\n"
    "TZOFFSETTO:-0500\r\n"
    "END:DAYLIGHT\r\n"
    "END:VTIMEZONE\r\n"
)


def _dateutil_accepts_rrule_parameters():
    try:
        rrule_module.rrulestr("RRULE;X-TEST=yes:FREQ=YEARLY;COUNT=1", dtstart=datetime.datetime(2000, 1, 1))
    except ValueError:
        return False
    return True


class _ListHandler(logging.Handler):
    def __init__(self):
        logging.Handler.__init__(self)
        self.records = []

    def emit(self, record):
        self.records.append(record)


@contextlib.contextmanager
def _captured_vobject_log(level=logging.WARNING):
    """
    Capture vobject.base's log records, in place of its own stream handler,
    so expected messages are checked rather than printed.
    """
    handler = _ListHandler()
    handlers, old_level = base.logger.handlers[:], base.logger.level
    base.logger.handlers = [handler]
    base.logger.setLevel(level)
    try:
        yield handler
    finally:
        base.logger.handlers = handlers
        base.logger.setLevel(old_level)


class TestVtimezoneYears(unittest.TestCase):
    """
    Generated VTIMEZONE year ranges, and UTC UNTIL in observance RRULEs.

    Backported from tests/test_vtimezone.py on master (#157).
    """

    def test_generated_vtimezone_covers_event_year(self):
        cases = [
            # before 2000: 1995 US rules, DST from April 2 to October 29
            ("America/Chicago", "19950715T120000", -5),
            # 2000-2006 rules also give -6 here; the extended range must not break it
            ("America/Chicago", "19951030T120000", -6),
            # southern hemisphere: daylight time already in effect on January 1
            ("Australia/Sydney", "19900301T120000", 11),
            ("Australia/Sydney", "19900601T120000", 10),
            # inside the default range, unchanged
            ("America/Chicago", "20260715T120000", -5),
            ("America/Chicago", "20261201T120000", -6),
            # Israel, last Friday of March: the 2027 onset ends a bounded rule
            ("Asia/Jerusalem", "20270326T120000", 3),
            # after 2030: rules are generated through the event's year
            ("Asia/Jerusalem", "20310401T120000", 3),
            # unchanged after 2030 where the last rule still holds
            ("America/Chicago", "20350715T120000", -5),
            # after 2037: the last rule stays open-ended, DST is not dropped
            ("America/Chicago", "20500715T120000", -5),
            ("America/Chicago", "20501201T120000", -6),
        ]
        for tzid, start, offset_hours in cases:
            serialized = base.readOne(_tzid_only_event(tzid, start)).serialize()
            tzinfo = _stored_vtimezone_tzinfo(serialized)
            naive = datetime.datetime.strptime(start, "%Y%m%dT%H%M%S")
            self.assertEqual(naive.replace(tzinfo=tzinfo).utcoffset(), datetime.timedelta(hours=offset_hours),
                             (tzid, start))

    def test_generated_vtimezone_default_range_output_unchanged(self):
        """
        Events inside 2001-2030 get the same VTIMEZONE as before.
        """
        serialized = base.readOne(_tzid_only_event("America/Chicago", "20260715T120000")).serialize()
        default = icalendar.TimezoneComponent(tzinfo=icalendar.getTzid("America/Chicago")).serialize()
        self.assertIn(default, serialized)

    def test_vtimezone_years(self):
        years = icalendar.vtimezoneYears
        self.assertEqual(years([]), (2000, 2030))
        self.assertEqual(years([2001, 2030]), (2000, 2030))
        self.assertEqual(years([2000]), (1999, 2030))
        self.assertEqual(years([1995, 2026]), (1994, 2030))
        self.assertEqual(years([2035]), (2000, 2035))
        self.assertEqual(years([2050]), (2000, 2037))
        self.assertEqual(years([1]), (1900, 2030))

    def test_datetime_years(self):
        years = icalendar.datetimeYears
        utc = icalendar.utc
        self.assertEqual(years(datetime.datetime(1995, 7, 15, 12)), [1995])
        self.assertFalse(years(datetime.date(1995, 7, 15)))
        self.assertFalse(years("19950715T120000"))
        self.assertEqual(years([datetime.datetime(1995, 1, 1), datetime.datetime(2050, 1, 1)]), [1995, 2050])
        self.assertEqual(years([(datetime.datetime(1990, 1, 1, tzinfo=utc), datetime.timedelta(hours=1))]), [1990])
        self.assertEqual(years([(datetime.datetime(2030, 12, 31, 23, tzinfo=utc),
                                 datetime.datetime(2031, 1, 2, 1, tzinfo=utc))]), [2030, 2031])

    def test_generated_vtimezone_covers_multidate_year(self):
        """
        A VTIMEZONE generated for an EXDATE or RDATE covers its datetimes' years.

        On master this test sets timezone-aware values in code; on 0.9.x a
        VTIMEZONE isn't generated for those (fixed on master by #165), so
        this uses parsed TZID parameters instead.
        """
        cases = [
            ("EXDATE;TZID=America/Chicago:19950715T120000", datetime.datetime(1995, 7, 15, 12), -5),
            ("RDATE;VALUE=PERIOD;TZID=America/Chicago:19950715T120000/PT1H", datetime.datetime(1995, 7, 15, 12), -5),
            ("RDATE;VALUE=PERIOD;TZID=Asia/Jerusalem:20301231T120000/20310401T120000",
             datetime.datetime(2031, 4, 1, 12), 3),
        ]
        for line, check_local, offset_hours in cases:
            serialized = base.readOne(_multidate_event(line)).serialize()
            tzinfo = _stored_vtimezone_tzinfo(serialized)
            self.assertEqual(check_local.replace(tzinfo=tzinfo).utcoffset(), datetime.timedelta(hours=offset_hours),
                             line)

    def test_vtimezone_utc_until_keeps_final_onset(self):
        """
        A UTC UNTIL equal to a rule's final onset keeps that onset (RFC 5545).
        """
        cases = [
            # the final onset, exactly at UNTIL, is kept
            (until_east_of_utc, datetime.datetime(2027, 3, 26, 12), 3),
            (until_east_of_utc, datetime.datetime(2026, 3, 27, 12), 3),
            (until_east_of_utc, datetime.datetime(2027, 3, 25, 12), 2),
            (until_west_of_utc, datetime.datetime(2006, 10, 28, 12), -5),
            (until_west_of_utc, datetime.datetime(2006, 10, 30, 12), -6),
        ]
        for vtimezone, local, offset_hours in cases:
            tzinfo = _gettzinfo(base.readOne(vtimezone))
            self.assertEqual(local.replace(tzinfo=tzinfo).utcoffset(), datetime.timedelta(hours=offset_hours),
                             local)

    def test_local_until(self):
        cases = [
            ("FREQ=YEARLY;UNTIL=20270326T000000Z", "+0200", "FREQ=YEARLY;UNTIL=20270326T020000"),
            ("UNTIL=20270325T203000Z;FREQ=YEARLY", "+0530", "UNTIL=20270326T020000;FREQ=YEARLY"),
            ("FREQ=YEARLY;until=20270326T000000z", "+013045", "FREQ=YEARLY;until=20270326T013045"),
            # unchanged: west of UTC or zero offset, no UTC UNTIL, a DATE UNTIL,
            # a local UNTIL, a bad offset, an overflow
            ("FREQ=YEARLY;UNTIL=20061029T070000Z", "-0500", "FREQ=YEARLY;UNTIL=20061029T070000Z"),
            ("FREQ=YEARLY;UNTIL=20061029T070000Z", "+0000", "FREQ=YEARLY;UNTIL=20061029T070000Z"),
            ("FREQ=YEARLY;BYMONTH=3", "+0200", "FREQ=YEARLY;BYMONTH=3"),
            ("FREQ=YEARLY;UNTIL=20270326", "+0200", "FREQ=YEARLY;UNTIL=20270326"),
            ("FREQ=YEARLY;UNTIL=20270326T000000", "+0200", "FREQ=YEARLY;UNTIL=20270326T000000"),
            ("FREQ=YEARLY;UNTIL=20270326T000000Z", "bad", "FREQ=YEARLY;UNTIL=20270326T000000Z"),
            ("FREQ=YEARLY;UNTIL=99991231T235959Z", "+0100", "FREQ=YEARLY;UNTIL=99991231T235959Z"),
        ]
        for rule, offsetfrom, expected in cases:
            self.assertEqual(icalendar.localUntil(rule, offsetfrom), expected, (rule, offsetfrom))

    @unittest.skipIf(not _dateutil_accepts_rrule_parameters(),
                     "this dateutil rejects any RRULE parameter, with or without the rewrite")
    def test_vtimezone_rrule_parameter_is_kept(self):
        """
        An observance RRULE with a parameter still parses when UNTIL is rewritten.
        """
        vtimezone = until_east_of_utc.replace("RRULE:FREQ=YEARLY;BYDAY=-1FR",
                                              "RRULE;X-TEST=yes:FREQ=YEARLY;BYDAY=-1FR")
        component = base.readOne(vtimezone)
        tzinfo = _gettzinfo(component)
        self.assertEqual(datetime.datetime(2027, 3, 26, 12, tzinfo=tzinfo).utcoffset(), datetime.timedelta(hours=3))
        self.assertEqual(component.daylight.rrule.params, {"X-TEST": ["yes"]})

    def test_vtimezone_west_of_utc_local_until_unchanged(self):
        """
        West of UTC, an UNTIL written as local time with Z reads as before.
        """
        vtimezone = until_west_of_utc.replace("UNTIL=20061029T070000Z", "UNTIL=20061029T020000Z")
        tzinfo = _gettzinfo(base.readOne(vtimezone))
        self.assertEqual(datetime.datetime(2006, 10, 30, 12, tzinfo=tzinfo).utcoffset(), datetime.timedelta(hours=-6))

    def test_generated_vtimezone_early_dates_serialize(self):
        """
        Early dates still serialize, with a VTIMEZONE for the TZID.
        """
        cases = [
            # before the 1900 floor
            ("America/Chicago", "00010601T120000"),
            ("Europe/Berlin", "00020601T120000"),
            # early history that breaks settzinfo's assumptions with pytz
            ("America/Bahia", "19100715T120000"),
            ("Asia/Kuala_Lumpur", "19330715T120000"),
        ]
        for tzid, start in cases:
            serialized = base.readOne(_tzid_only_event(tzid, start)).serialize()
            self.assertIn("TZID:" + tzid, serialized)

    def test_generated_vtimezone_falls_back_to_default_range(self):
        """
        If settzinfo fails for the extended range, the default range is used and a warning is logged.
        """
        original = icalendar.TimezoneComponent.settzinfo

        def settzinfo(self, tzinfo, start=2000, end=2030):
            if (start, end) != (2000, 2030):
                raise OverflowError("date value out of range")
            return original(self, tzinfo, start, end)

        icalendar.TimezoneComponent.settzinfo = settzinfo
        try:
            with _captured_vobject_log() as handler:
                serialized = base.readOne(_tzid_only_event("America/Chicago", "19950715T120000")).serialize()
        finally:
            icalendar.TimezoneComponent.settzinfo = original
        default = icalendar.TimezoneComponent(tzinfo=icalendar.getTzid("America/Chicago")).serialize()
        self.assertIn(default, serialized)
        self.assertTrue(any("America/Chicago" in r.getMessage() and "1994-2030" in r.getMessage()
                            for r in handler.records))


class TestVtimezoneRules(unittest.TestCase):
    """Which RRULEs a VTIMEZONE may have: dateutil would expand any of them."""

    CALENDAR = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\nBEGIN:VTIMEZONE\r\nTZID:X\r\n{0}"
        "BEGIN:DAYLIGHT\r\nDTSTART:19700329T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU\r\n"
        "TZOFFSETFROM:+0100\r\nTZOFFSETTO:+0200\r\nEND:DAYLIGHT\r\n"
        "END:VTIMEZONE\r\nEND:VCALENDAR\r\n"
    )
    STANDARD = (
        "BEGIN:STANDARD\r\nDTSTART:{0}\r\nRRULE{1}\r\n"
        "TZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\nEND:STANDARD\r\n"
    )
    REFUSED = [
        # frequent
        "FREQ=SECONDLY",
        "FREQ=MINUTELY",
        "FREQ=HOURLY",
        "FREQ=DAILY",
        "FREQ=WEEKLY",
        "FREQ=MONTHLY",
        "FREQ=SECONDLY;COUNT=1",
        "FREQ=SECONDLY;UNTIL=19701025T030000Z",
        "FREQ=SECONDLY;BYMONTH=2;BYMONTHDAY=30",
        # several onsets a year
        "FREQ=YEARLY;BYHOUR=%s;BYMINUTE=%s;BYSECOND=%s" % tuple(
            ",".join(str(i) for i in range(n)) for n in (24, 60, 60)),
        "FREQ=YEARLY;BYSECOND=0,1",
        "FREQ=YEARLY;BYDAY=SU",
        "FREQ=YEARLY;BYMONTH=10;BYDAY=SU",
        "FREQ=YEARLY;BYMONTH=3,10;BYDAY=-1SU",
        "FREQ=YEARLY;BYMONTH=10;BYDAY=1SU,2SU",
        "FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=1,2",
        "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYMONTHDAY=1,8",
        "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYMONTHDAY=1,-1",
        # never
        "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30",
        "FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=32",
        "FREQ=YEARLY;BYMONTH=13;BYDAY=1SU",
        "FREQ=YEARLY;BYMONTH=10;BYDAY=6SU",
        "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29;INTERVAL=4",
        "FREQ=YEARLY;BYMONTH=2;BYDAY=5SU;INTERVAL=4",
        "FREQ=YEARLY;BYYEARDAY=366;INTERVAL=4",
        "FREQ=YEARLY;BYMONTH=10;BYDAY=5SU;INTERVAL=400",
        # more than 40 times in a row without a match
        "FREQ=YEARLY;BYMONTH=2;BYDAY=5SU;INTERVAL=57",
        # out of range or malformed
        "FREQ=YEARLY;INTERVAL=0",
        "FREQ=YEARLY;INTERVAL=-1",
        "FREQ=YEARLY;INTERVAL=" + "9" * 5000,
        "FREQ=YEARLY;COUNT=0",
        "FREQ=YEARLY;COUNT=-1",
        "FREQ=YEARLY;UNTIL=someday",
        "FREQ=YEARLY;UNTIL=20250230T000000",
        "FREQ=YEARLY;BYHOUR=24",
        "FREQ=YEARLY;BYDAY=0SU",
        "FREQ=YEARLY;BYMONTHDAY=0",
        "FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=0,1",
        "FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=0;BYDAY=SU",
        "FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=0;COUNT=5",
        "FREQ=YEARLY;FREQ=SECONDLY",
        "FREQ=YEARLY;X-PART=1",
        "FREQ=YEARLY;",
        "BYMONTH=10",
    ]
    ACCEPTED = [
        ("19701025T030000", "FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU"),
        ("19701025T030000", "freq=yearly;byday=-1su;bymonth=10;wkst=su"),
        ("19701004T020000", "FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=10;UNTIL=20061001T020000"),
        ("19701004T020000", "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYSETPOS=1"),
        ("19701025T020000", "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYSETPOS=-1"),
        ("19701011T020000", "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYMONTHDAY=8,9,10,11,12,13,14"),
        ("19701025T020000", "FREQ=YEARLY;BYMONTH=10;BYDAY=SU;BYMONTHDAY=-1,-2,-3,-4,-5,-6,-7"),
        ("19701001T000000", "FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=1"),
        ("19701031T000000", "FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=-1;COUNT=20"),
        ("19701001T000000", "FREQ=YEARLY"),
        ("19701001T000000", "FREQ=YEARLY;COUNT=3"),
        ("19720229T000000", "FREQ=YEARLY"),
        ("19720229T000000", "FREQ=YEARLY;BYDAY=TU;BYMONTH=2;BYMONTHDAY=29"),
        ("19701001T000000", "FREQ=YEARLY;INTERVAL=3;UNTIL=20200101"),
        ("19701001T000000", "FREQ=YEARLY;BYMONTH=10;BYDAY=5SU;INTERVAL=7"),
        ("19701001T000000", "FREQ=YEARLY;INTERVAL=11"),
        ("19701001T000000", "FREQ=YEARLY;INTERVAL=40;COUNT=5"),
        ("19701001T000000", "FREQ=YEARLY;INTERVAL=999;BYMONTH=10;BYDAY=-1SU"),
        ("19701001T000000", "FREQ=YEARLY;INTERVAL=18446744073709551615"),
        ("19720229T000000", "FREQ=YEARLY;INTERVAL=3"),
        ("19720229T000000", "FREQ=YEARLY;INTERVAL=4;BYMONTH=2;BYMONTHDAY=29"),
        ("20000229T000000", "FREQ=YEARLY;INTERVAL=100"),
        ("19701001T000000", "FREQ=YEARLY;BYYEARDAY=-1"),
        ("19701001T000000", "FREQ=YEARLY;BYYEARDAY=100,101,102,103,104,105,106;BYDAY=WE"),
        ("19701001T000000", "FREQ=YEARLY;BYDAY=20MO"),
        ("19701001T000000", "FREQ=YEARLY;BYDAY=-53TH"),
        ("19701001T000000", "FREQ=YEARLY;BYMONTH=10;BYDAY=1SU;BYHOUR=2;BYMINUTE=30;BYSECOND=15"),
    ]

    def read(self, start, rule, times=1):
        if rule[0] != ";":
            rule = ":" + rule
        return base.readOne(self.CALENDAR.format(self.STANDARD.format(start, rule) * times))

    def test_refused(self):
        for rule in self.REFUSED:
            with self.assertRaises(ParseError, msg=rule[:60]):
                self.read("19701025T030000", rule)

    def test_implied_day_that_does_not_exist_is_refused(self):
        """With no BYMONTHDAY the day is DTSTART's: here the 31st of April."""
        with self.assertRaises(ParseError):
            self.read("19700331T000000", "FREQ=YEARLY;BYMONTH=4")

    def test_line_break_in_a_value_is_refused(self):
        """A decoded value can hold a second RRULE line, which dateutil would read."""
        with self.assertRaises(ParseError):
            self.read("19700101T000000",
                      ";ENCODING=QUOTED-PRINTABLE:FREQ=YEARLY=0D=0ARRULE:FREQ=SECONDLY")

    def test_accepted(self):
        for start, rule in self.ACCEPTED:
            tzinfo = self.read(start, rule).vtimezone.tzinfo
            first = datetime.datetime(1980, 1, 1, tzinfo=tzinfo).utcoffset()
            self.assertIn(first, (datetime.timedelta(hours=1), datetime.timedelta(hours=2)))

    def test_early_dtstart_is_accepted(self):
        """Outlook starts its rules in 1601, .NET software in the year 1."""
        for start in ("16010101T030000", "00010101T030000"):
            tzinfo = self.read(start, "FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10").vtimezone.tzinfo
            self.assertEqual(datetime.datetime(2026, 1, 1, tzinfo=tzinfo).utcoffset(), datetime.timedelta(hours=1))

    def test_whole_history(self):
        """A zone's whole history is accepted, even with no UNTIL."""
        summer, winter = datetime.timedelta(hours=2), datetime.timedelta(hours=1)
        for until in (";UNTIL={0}1231T000000Z", ""):
            text = "".join(
                "BEGIN:DAYLIGHT\r\nDTSTART:{0}0301T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU{1}\r\n"
                "TZOFFSETFROM:+0100\r\nTZOFFSETTO:+0200\r\nEND:DAYLIGHT\r\n".format(year, until.format(year))
                + self.STANDARD.format("{0}1001T030000".format(year),
                                       ":FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU" + until.format(year))
                for year in range(1850, 2030))
            tzinfo = base.readOne(self.CALENDAR.format(text)).vtimezone.tzinfo
            for year in (1851, 1970, 2029):
                self.assertEqual(tzinfo.utcoffset(datetime.datetime(year, 7, 1)), summer)
                self.assertEqual(tzinfo.utcoffset(datetime.datetime(year, 12, 1)), winter)

    def test_number_of_rules_is_limited(self):
        """The calendar's own DAYLIGHT rule counts too."""
        self.read("19700101T000000", "FREQ=YEARLY", vtimezone.MAX_RULES - 1)
        with self.assertRaises(ParseError):
            self.read("19700101T000000", "FREQ=YEARLY", vtimezone.MAX_RULES)

    def test_onsets_match_dateutil(self):
        """Onsets.before() gives dateutil's answer around every onset."""
        second = datetime.timedelta(seconds=1)
        for start, rule in self.ACCEPTED:
            dtstart = datetime.datetime.strptime(start, "%Y%m%dT%H%M%S")
            expected = rruleset(cache=True)
            expected.rrule(rrule_module.rrulestr(rule.upper(), dtstart=dtstart))
            expected.rdate(dtstart)
            own = vtimezone.Onsets([vtimezone.YearlyRule(rule, dtstart)], [vtimezone.to_seconds(dtstart)])
            for onset in list(itertools.islice(expected, 60)):
                for dt in (onset - second, onset, onset + second, onset + second / 2):
                    for inc in (False, True):
                        self.assertEqual(own.before(dt, inc=inc), expected.before(dt, inc=inc), (rule, dt, inc))

    def test_onsets_can_be_iterated(self):
        """Radicale, for one, goes through a VTIMEZONE's onsets."""
        low, high = datetime.datetime(1971, 1, 1), datetime.datetime(2100, 1, 1)
        for start, rule in self.ACCEPTED:
            dtstart = datetime.datetime.strptime(start, "%Y%m%dT%H%M%S")
            extra = datetime.datetime(1985, 5, 5)
            expected = rruleset()
            expected.rrule(rrule_module.rrulestr(rule.upper(), dtstart=dtstart))
            for date in (extra, dtstart, extra):
                expected.rdate(date)
            own = vtimezone.Onsets([vtimezone.YearlyRule(rule, dtstart)],
                                   [vtimezone.to_seconds(date) for date in (extra, dtstart, extra)])
            self.assertEqual(list(itertools.islice(own, 60)), list(itertools.islice(expected, 60)), rule)
            self.assertEqual(own.between(low, high), expected.between(low, high), rule)
            self.assertEqual(own.after(low), expected.after(low), rule)
            self.assertEqual(own[0], expected[0], rule)

        # as made from a VTIMEZONE, and to its end
        tzinfo = self.read("19701025T030000", "FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU;UNTIL=19731231T000000").vtimezone.tzinfo
        self.assertEqual(sorted([onset.year for onset in itertools.islice(comp.rrule, 5)] for comp in tzinfo._comps),
                         [[1970, 1971, 1972, 1973], [1970, 1971, 1972, 1973, 1974]])

    def test_bymonthday_0(self):
        """Not valid, but found in real calendars: the offset changes when the month starts."""
        tzinfo = self.read("19700101T000000", "FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=0").vtimezone.tzinfo
        for month, day, hours in ((1, 1, 1), (1, 20, 1), (3, 1, 1), (7, 1, 2), (12, 31, 2)):
            self.assertEqual(datetime.datetime(2025, month, day, 12, tzinfo=tzinfo).utcoffset(),
                             datetime.timedelta(hours=hours))

    def test_long_count_matches_dateutil(self):
        for start, rule in (
            ("19700331T000000", "FREQ=YEARLY;BYMONTH=3;BYDAY=1SU;COUNT=401"),
            ("00010101T000000", "FREQ=YEARLY;COUNT=5000"),
            ("00010601T000000", "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29;COUNT=500"),
            ("00010601T000000", "FREQ=YEARLY;BYMONTH=2;BYDAY=5MO;COUNT=300"),
            ("16010101T000000", "FREQ=YEARLY;INTERVAL=7;BYMONTH=10;BYDAY=5SU;COUNT=450"),
            ("00010101T000000", "FREQ=YEARLY;INTERVAL=3;COUNT=3000;UNTIL=80000101T000000"),
            ("19700101T000000", "FREQ=YEARLY;COUNT=9000"),
            ("19700101T000000", "FREQ=YEARLY;COUNT=1000000000"),
        ):
            dtstart = datetime.datetime.strptime(start, "%Y%m%dT%H%M%S")
            last = list(rrule_module.rrulestr(rule, dtstart=dtstart))[-1]
            own = vtimezone.YearlyRule(rule, dtstart).before(vtimezone.to_seconds(datetime.datetime.max))
            self.assertEqual(own, vtimezone.to_seconds(last), rule)

    def test_lookup_cost_does_not_depend_on_dtstart(self):
        """The onsets between DTSTART and the time asked about aren't computed."""
        calls = []
        onset = vtimezone.YearlyRule.onset
        vtimezone.YearlyRule.onset = lambda self, year: calls.append(year) or onset(self, year)
        try:
            tzinfo = self.read("00010101T000000", "FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU").vtimezone.tzinfo
            del calls[:]
            offset = tzinfo.utcoffset(datetime.datetime(9998, 1, 15))
        finally:
            vtimezone.YearlyRule.onset = onset
        self.assertEqual(offset, datetime.timedelta(hours=1))
        self.assertTrue(len(calls) <= 4, calls)

    def test_exceptions_in_a_decoded_value_are_refused(self):
        for line in ("EXRULE:FREQ=YEARLY", "EXDATE:19701025T030000"):
            with self.assertRaises(ParseError):
                self.read("19700101T000000", ";ENCODING=QUOTED-PRINTABLE:FREQ=YEARLY=0D=0A" + line)


class TestTzidScoping(unittest.TestCase):
    """
    Tests for ZoneInfo TZID fallback and per-VCALENDAR VTIMEZONE scoping (#155).
    """

    us_eastern = (
        "BEGIN:VTIMEZONE\r\n"
        "TZID:US/Eastern\r\n"
        "BEGIN:STANDARD\r\n"
        "DTSTART:20001029T020000\r\n"
        "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10;UNTIL=20061029T060000Z\r\n"
        "TZNAME:EST\r\n"
        "TZOFFSETFROM:-0400\r\n"
        "TZOFFSETTO:-0500\r\n"
        "END:STANDARD\r\n"
        "BEGIN:STANDARD\r\n"
        "DTSTART:20071104T020000\r\n"
        "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=11\r\n"
        "TZNAME:EST\r\n"
        "TZOFFSETFROM:-0400\r\n"
        "TZOFFSETTO:-0500\r\n"
        "END:STANDARD\r\n"
        "BEGIN:DAYLIGHT\r\n"
        "DTSTART:20000402T020000\r\n"
        "RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=4;UNTIL=20060402T070000Z\r\n"
        "TZNAME:EDT\r\n"
        "TZOFFSETFROM:-0500\r\n"
        "TZOFFSETTO:-0400\r\n"
        "END:DAYLIGHT\r\n"
        "BEGIN:DAYLIGHT\r\n"
        "DTSTART:20070311T020000\r\n"
        "RRULE:FREQ=YEARLY;BYDAY=2SU;BYMONTH=3\r\n"
        "TZNAME:EDT\r\n"
        "TZOFFSETFROM:-0500\r\n"
        "TZOFFSETTO:-0400\r\n"
        "END:DAYLIGHT\r\n"
        "END:VTIMEZONE\r\n"
    )

    def test_tzid_fallback_recurrence_across_dst(self):
        if icalendar.zoneinfo is None:
            self.skipTest("zoneinfo not available")
        ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:tzid-only-weekly\r\n"
            "DTSTART;TZID=America/Chicago:20270301T090000\r\n"
            "RRULE:FREQ=WEEKLY;COUNT=4\r\n"
            "SUMMARY:Weekly DST\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        cal = base.readOne(ics)
        utc_hours = [dt.astimezone(utc).strftime("%Y%m%dT%H%M") for dt in cal.vevent.getrruleset()]
        self.assertEqual(utc_hours, ["20270301T1500", "20270308T1500", "20270315T1400", "20270322T1400"])

        fall_ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:tzid-only-fall\r\n"
            "DTSTART;TZID=America/Chicago:20271025T090000\r\n"
            "RRULE:FREQ=WEEKLY;COUNT=4\r\n"
            "SUMMARY:Fall Back\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        fall_cal = base.readOne(fall_ics)
        fall_utc = [dt.astimezone(utc).strftime("%Y%m%dT%H%M") for dt in fall_cal.vevent.getrruleset()]
        self.assertEqual(fall_utc, ["20271025T1400", "20271101T1400", "20271108T1500", "20271115T1500"])

    def test_tzid_fallback_does_not_poison_vtimezone(self):
        bare_ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:bare-chicago\r\n"
            "DTSTART;TZID=America/Chicago:20270301T090000\r\n"
            "SUMMARY:Bare TZID\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        base.readOne(bare_ics)
        self.assertIsNone(icalendar.getTzid("America/Chicago", smart=False))

        vtz_ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VTIMEZONE\r\n"
            "TZID:America/Chicago\r\n"
            "BEGIN:STANDARD\r\n"
            "DTSTART:20071104T020000\r\n"
            "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU\r\n"
            "TZOFFSETFROM:-0500\r\n"
            "TZOFFSETTO:-0600\r\n"
            "TZNAME:CST\r\n"
            "END:STANDARD\r\n"
            "BEGIN:DAYLIGHT\r\n"
            "DTSTART:20070311T020000\r\n"
            "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU\r\n"
            "TZOFFSETFROM:-0600\r\n"
            "TZOFFSETTO:-0500\r\n"
            "TZNAME:CDT\r\n"
            "END:DAYLIGHT\r\n"
            "END:VTIMEZONE\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:vtz-chicago\r\n"
            "DTSTART;TZID=America/Chicago:20270301T090000\r\n"
            "RRULE:FREQ=WEEKLY;COUNT=4\r\n"
            "SUMMARY:With VTIMEZONE\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        cal = base.readOne(vtz_ics)
        if icalendar.zoneinfo is not None:
            self.assertNotIsInstance(cal.vevent.dtstart.value.tzinfo, icalendar.zoneinfo.ZoneInfo)
        utc_hours = [dt.astimezone(utc).strftime("%Y%m%dT%H%M") for dt in cal.vevent.getrruleset()]
        self.assertEqual(utc_hours, ["20270301T1500", "20270308T1500", "20270315T1400", "20270322T1400"])

    def test_vtimezone_scoped_per_calendar(self):
        cal1_ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VTIMEZONE\r\n"
            "TZID:CustomTestZone\r\n"
            "BEGIN:STANDARD\r\n"
            "DTSTART:20000101T000000\r\n"
            "TZOFFSETFROM:+0200\r\n"
            "TZOFFSETTO:+0200\r\n"
            "TZNAME:CTZ1\r\n"
            "END:STANDARD\r\n"
            "END:VTIMEZONE\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:custom-1\r\n"
            "DTSTART;TZID=CustomTestZone:20270601T120000\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        cal2_ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VTIMEZONE\r\n"
            "TZID:CustomTestZone\r\n"
            "BEGIN:STANDARD\r\n"
            "DTSTART:20000101T000000\r\n"
            "TZOFFSETFROM:-0400\r\n"
            "TZOFFSETTO:-0400\r\n"
            "TZNAME:CTZ2\r\n"
            "END:STANDARD\r\n"
            "END:VTIMEZONE\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:custom-2\r\n"
            "DTSTART;TZID=CustomTestZone:20270601T120000\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        cal1 = base.readOne(cal1_ics)
        cal2 = base.readOne(cal2_ics)
        self.assertEqual(cal1.vevent.dtstart.value.utcoffset(), datetime.timedelta(hours=2))
        self.assertEqual(cal2.vevent.dtstart.value.utcoffset(), datetime.timedelta(hours=-4))
        self.assertIsNone(icalendar.getTzid("CustomTestZone", smart=False))
        self.assertIn("TZOFFSETTO:+0200", cal1.serialize())
        self.assertIn("TZOFFSETTO:-0400", cal2.serialize())

    def test_tzid_fallback_invalid_names(self):
        """
        Invalid TZIDs resolve to None, each logged as unknown (captured here,
        so the expected errors don't clutter the test output); a path is
        never read as a time zone file.
        """
        bad_tzids = ("America", "Nope/Zone", "../etc/passwd", "/etc/passwd", "A" * 300)
        handler = _ListHandler()
        root = logging.getLogger()
        root.addHandler(handler)
        try:
            self.assertIsNone(icalendar.getTzid(None))
            self.assertIsNone(icalendar.getTzid(""))
            for bad_tzid in bad_tzids:
                self.assertIsNone(icalendar.getTzid(bad_tzid))
        finally:
            root.removeHandler(handler)
        messages = [r.getMessage() for r in handler.records]
        for bad_tzid in bad_tzids:
            self.assertTrue(any(repr(bad_tzid) in m for m in messages), bad_tzid)

    def test_tzid_fallback_historical_and_irregular_zones(self):
        chicago_1995 = base.readOne(
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:chicago-1995\r\n"
            "DTSTART;TZID=America/Chicago:19950715T120000\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        self.assertEqual(
            chicago_1995.vevent.dtstart.value.astimezone(utc),
            datetime.datetime(1995, 7, 15, 17, 0, tzinfo=utc),
        )

        jerusalem_2027 = base.readOne(
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:jerusalem-2027\r\n"
            "DTSTART;TZID=Asia/Jerusalem:20270326T120000\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        self.assertEqual(
            jerusalem_2027.vevent.dtstart.value.astimezone(utc),
            datetime.datetime(2027, 3, 26, 9, 0, tzinfo=utc),
        )

    def test_zoneinfo_vtimezone_serialization(self):
        if icalendar.zoneinfo is None:
            self.skipTest("zoneinfo not available")
        cal = base.Component("VCALENDAR")
        cal.setBehavior(icalendar.VCalendar2_0)
        ev = cal.add("vevent")
        ev.add("dtstart").value = datetime.datetime(
            2008, 10, 12, 9, tzinfo=icalendar.zoneinfo.ZoneInfo("US/Eastern")
        )
        serialized = cal.serialize()
        self.assertIn(self.us_eastern.replace("\r\n", "\n"), serialized.replace("\r\n", "\n"))

        chicago = icalendar.TimezoneComponent(
            tzinfo=icalendar.zoneinfo.ZoneInfo("America/Chicago")
        ).serialize()
        self.assertIn("TZID:America/Chicago", chicago)
        self.assertIn("DTSTART:20070311T020000", chicago)
        self.assertIn("DTSTART:20071104T020000", chicago)
        self.assertIn("TZOFFSETFROM:-0600", chicago)
        self.assertIn("TZOFFSETTO:-0500", chicago)
        self.assertIn("TZOFFSETFROM:-0500", chicago)
        self.assertIn("TZOFFSETTO:-0600", chicago)

    def test_duplicate_and_pickle_preserve_vtimezone_scoping(self):
        ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VTIMEZONE\r\n"
            "TZID:America/Chicago\r\n"
            "BEGIN:STANDARD\r\n"
            "DTSTART:19700101T000000\r\n"
            "TZOFFSETFROM:+0100\r\n"
            "TZOFFSETTO:+0100\r\n"
            "TZNAME:TEST\r\n"
            "END:STANDARD\r\n"
            "END:VTIMEZONE\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:dup-1\r\n"
            "DTSTART;TZID=America/Chicago:20260101T120000\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        cal = base.readOne(ics)

        dup = cal.duplicate(cal)
        dup.vevent.dtstart.value = "20260101T120000"
        dup.vevent.dtstart.isNative = False
        dup.vevent.dtstart.params = {"TZID": ["America/Chicago"]}
        dup.transformChildrenToNative()
        self.assertEqual(dup.vevent.dtstart.value.utcoffset(), datetime.timedelta(hours=1))

        tz_only = base.readOne(ics)
        del tz_only.contents["vevent"]
        self.assertEqual(copy.deepcopy(tz_only).vtimezone.tzid.value, "America/Chicago")
        self.assertEqual(pickle.loads(pickle.dumps(tz_only)).vtimezone.tzid.value, "America/Chicago")

    def test_tzid_fallback_case_insensitive(self):
        if icalendar.zoneinfo is None:
            self.skipTest("zoneinfo not available")
        tz = icalendar.getTzid("america/chicago")
        self.assertIsInstance(tz, icalendar.zoneinfo.ZoneInfo)
        self.assertEqual(tz.key, "America/Chicago")

    def test_tzid_fallback_case_insensitive_file_system(self):
        """
        On a case-insensitive file system (macOS) ZoneInfo() opens
        "america/chicago" and keeps that key; getTzid() must still give the
        canonical name, so TZIDs are written the same on every system.
        """
        zoneinfo = icalendar.zoneinfo
        if zoneinfo is None:
            self.skipTest("zoneinfo not available")
        names = set(name.lower() for name in zoneinfo.available_timezones())

        class FakeZone(object):
            def __init__(self, key):
                self.key = key

        def case_insensitive(key):
            # like ZoneInfo on macOS: any spelling opens the file, the key is kept
            if key.lower() not in names:
                raise zoneinfo.ZoneInfoNotFoundError(key)
            return FakeZone(key)

        real = zoneinfo.ZoneInfo
        zoneinfo.ZoneInfo = case_insensitive
        try:
            tz = icalendar.getTzid("america/chicago")
        finally:
            zoneinfo.ZoneInfo = real
        self.assertEqual(tz.key, "America/Chicago")

    def test_tzinfo_eq_zoneinfo_and_pytz(self):
        if icalendar.zoneinfo is None:
            self.skipTest("zoneinfo not available")
        try:
            import pytz
        except ImportError:
            self.skipTest("pytz not installed")

        for name in ("America/Chicago", "Australia/Sydney", "Asia/Jerusalem"):
            zi = icalendar.zoneinfo.ZoneInfo(name)
            pz = pytz.timezone(name)
            self.assertTrue(icalendar.tzinfo_eq(zi, pz, 2026, 2027))
            self.assertTrue(icalendar.tzinfo_eq(pz, zi, 2026, 2027))

    def test_zoneinfo_nuuk_historical_until_roundtrip(self):
        if icalendar.zoneinfo is None:
            self.skipTest("zoneinfo not available")
        ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//Test//EN\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:nuuk-2026\r\n"
            "DTSTART;TZID=America/Nuuk:20261030T120000\r\n"
            "RRULE:FREQ=DAILY;COUNT=5\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        cal = base.readOne(ics)
        before = [dt.utcoffset() for dt in cal.vevent.getrruleset()]
        reparsed = base.readOne(cal.serialize())
        after = [dt.utcoffset() for dt in reparsed.vevent.getrruleset()]
        self.assertEqual(before, after)
        self.assertEqual(after[-1], datetime.timedelta(hours=-2))


class TestRecurrenceRules(unittest.TestCase):
    """getrruleset() refuses rules that dateutil would search without end or in vain."""

    REFUSED = [
        "FREQ=YEARLY;INTERVAL=0",
        "FREQ=DAILY;INTERVAL=0;COUNT=3",
        "FREQ=DAILY;INTERVAL=-1",
        "FREQ=DAILY;INTERVAL=1;INTERVAL=0",
        "RRULE:INTERVAL=0;FREQ=DAILY",
        "RRULE:FREQ=DAILY RRULE:INTERVAL=0;FREQ=DAILY",
        "FREQ=YEARLY;INTERVAL=0;BYMONTH=2;BYMONTHDAY=30",
        "FREQ=SECONDLY;BYMONTH=2;BYMONTHDAY=30",
        "FREQ=DAILY;BYMONTH=2;BYMONTHDAY=-30,31",
        "FREQ=MONTHLY;BYMONTH=4,6,9,11;BYMONTHDAY=31",
        "FREQ=DAILY;BYMONTHDAY=32",
        "FREQ=DAILY;BYMONTH=13",
    ]
    ACCEPTED = [
        ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29", 2000, 2, 29),
        ("FREQ=YEARLY;BYMONTH=2,3;BYMONTHDAY=30", 2000, 3, 30),
        ("FREQ=MONTHLY;BYMONTHDAY=-31", 2000, 3, 1),
        ("FREQ=DAILY;BYMONTHDAY=30,31;BYMONTH=4", 2000, 4, 30),
        ("FREQ=DAILY;INTERVAL=2", 2000, 1, 30),
    ]

    @staticmethod
    def make_event(name, rule):
        event = iCalendar().add("vevent")
        event.add("dtstart").value = datetime.datetime(2000, 1, 30, 9)
        event.add(name).value = rule
        return event

    def test_refused(self):
        for rule in self.REFUSED:
            for name in ("rrule", "exrule"):
                for add_rdate in (False, True):
                    event = self.make_event(name, rule)
                    self.assertRaises(ValueError, event.getrruleset, addRDate=add_rdate)

    def test_accepted(self):
        for rule, year, month, day in self.ACCEPTED:
            event = self.make_event("rrule", rule)
            self.assertEqual(event.getrruleset()[0], datetime.datetime(year, month, day, 9))

    def test_day_taken_from_dtstart(self):
        """With no BYMONTHDAY, dateutil uses DTSTART's day.  30 February isn't an error then."""
        event = self.make_event("rrule", "FREQ=YEARLY;BYMONTH=2")
        self.assertEqual(list(event.getrruleset()), [])

    def test_reading_and_writing_are_unaffected(self):
        text = self.make_event("rrule", "FREQ=DAILY;INTERVAL=0").serialize(validate=False)
        self.assertTrue("RRULE:FREQ=DAILY;INTERVAL=0" in text)
        self.assertEqual(base.readOne(text).rrule.value, "FREQ=DAILY;INTERVAL=0")


if __name__ == '__main__':
    unittest.main()
