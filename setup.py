"""
VObject: module for reading vCard and vCalendar files

Description
-----------

Parses iCalendar and vCard files into Python data structures, decoding the
relevant encodings. Also serializes vobject data structures to iCalendar, vCard,
or (experimentally) hCalendar unicode strings.

Requirements
------------

Requires Python 2.7 or later, with dateutil, pytz, and six.

Recent changes
--------------
See the release notes at

- https://github.com/py-vobject/vobject/releases

For older releases, see

- http://py-vobject.github.io/#release-history
"""

from setuptools import setup, find_packages

doclines = (__doc__ or '').splitlines()

setup(name = "vobject",
      author = "Jeffrey Harris",
      author_email = "jeffrey@osafoundation.org",
      maintainer = "David Arnold",
      maintainer_email="davida@pobox.com",
      license = "Apache",
      zip_safe = True,
      project_urls = {
          "Home": "http://py-vobject.github.io/",
          "GitHub": "https://github.com/py-vobject/vobject",
          "Download": "https://github.com/py-vobject/vobject/releases",
          "Issues": "https://github.com/py-vobject/vobject/issues",
      },
      entry_points = {
            'console_scripts': [
                  'ics_diff = vobject.ics_diff:main',
                  'change_tz = vobject.change_tz:main'
            ]
      },
      include_package_data = True,
      install_requires=["python-dateutil >= 2.5.0; python_version < '3.10'",
                        "python-dateutil >= 2.7.0; python_version >= '3.10'",
                        "pytz", 'six',
                        "backports.zoneinfo; python_version >= '3.6' and python_version < '3.9'",
                        "tzdata; python_version >= '3.6'"],
      platforms = ["any"],
      packages = find_packages(),
      description = "A full-featured Python package for parsing and creating "
                    "iCalendar and vCard files",
      long_description = "\n".join(doclines[2:]),
      long_description_content_type = "text/x-rst",
      keywords = ['vobject', 'icalendar', 'vcard', 'ics', 'vcs', 'hcalendar'],
      test_suite="tests",
      classifiers = [c.strip() for c in """
      Development Status :: 5 - Production/Stable
      Environment :: Console
      Intended Audience :: Developers
      License :: OSI Approved :: Apache Software License
      Natural Language :: English
      Operating System :: OS Independent
      Programming Language :: Python
      Programming Language :: Python :: 2.7
      Programming Language :: Python :: 3
      Topic :: Text Processing""".strip().splitlines()],
      )
