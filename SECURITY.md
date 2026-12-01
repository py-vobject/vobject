# Security Policy

## Supported Versions

Security fixes are primarily developed for the latest release of vObject.

Security fixes may be backported to the 0.9.x series on a case-by-case basis. Users are encouraged to upgrade to the latest available release.

## Reporting a Vulnerability

If you discover a potential security vulnerability in vObject, please report it privately through [GitHub's private vulnerability reporting feature](https://github.com/py-vobject/vobject/security/advisories/new).

Please do not disclose vulnerabilities through public issues, pull requests, or discussions before they have been addressed.

Your report should include, where applicable:

- A description of the vulnerability and its potential security impact.
- Affected vObject and Python versions.
- A minimal, reproducible proof of concept.
- Steps to reproduce the issue.
- Any known mitigations or suggested fixes.

Security reports may include, but are not limited to:

- Denial of service through maliciously crafted iCalendar or vCard data.
- Uncontrolled CPU or memory consumption.
- Injection vulnerabilities.
- Unintended disclosure or modification of sensitive data.
- Arbitrary code execution.

If you are unsure whether an issue constitutes a security vulnerability, please report it privately.

## Coordinated Disclosure

We aim to acknowledge and investigate security reports as soon as possible. As vObject is maintained by volunteers, response times may vary.

We encourage coordinated vulnerability disclosure and will work with reporters to agree on an appropriate disclosure timeline.

Where appropriate, we will publish a GitHub Security Advisory, request a CVE identifier, and credit the reporter unless they prefer to remain anonymous.

We appreciate good-faith security research and contributions that help improve the security of vObject and its downstream users.
