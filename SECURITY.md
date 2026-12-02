# Security Policy

## Supported Versions

_master_ branch currently hosts feature development for the next major
release of vobject.  _branch-0.9_ is the current stable production
branch, and is widely deployed in applications and packaged in Linux
distributions.

Security fixes might apply to either or both branches.

## Reporting a Vulnerability

If you discover a potential security vulnerability in vobject, please
report it privately through [GitHub's private vulnerability reporting
feature](https://github.com/py-vobject/vobject/security/advisories/new).

Please do not disclose significant vulnerabilities through public
issues, pull requests, or discussions before they have been addressed.

Your report should include, where applicable:

- A description of the vulnerability and its potential security impact.
- Affected vobject and Python versions.
- A minimal, reproducible proof of concept.
  - The best format is a small Python script containing an embedded
    card string, like the unit tests from the _master_ branch.
  - If the vulnerability applies to both 0.9.x and 1.x branches,
    distinct reproductions are appreciated if necessary.
- Steps to reproduce the issue.
- Any known mitigations or suggested fixes.
  - Patches against either or both branches are very helpful.

Security reports may include, but are not limited to:

- Denial of service through maliciously crafted iCalendar or vCard
  data.
- Uncontrolled CPU or memory consumption.
- Injection vulnerabilities.
- Unintended disclosure or modification of sensitive data.
- Arbitrary code execution.

If you are unsure whether an issue constitutes a security
vulnerability, please report it privately.

## Coordinated Disclosure

We aim to acknowledge and investigate security reports as soon as
possible. As vobject is maintained by volunteers, response times may
vary.

We encourage coordinated vulnerability disclosure and will work with
reporters to agree on an appropriate disclosure timeline.  Note that
vobject releases are published via GitHub releases, then pushed to
PyPI, and then picked up by operating system distributions.

Where appropriate, we will publish a GitHub Security Advisory, request
a CVE identifier, and credit the reporter unless they prefer to remain
anonymous.

We appreciate good-faith security research and contributions that help
improve the security of vobject and its downstream users.
