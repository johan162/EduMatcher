# Security Policy

EduMatcher (MarketSim) is an educational exchange. It is not built to protect
real money or to face an untrusted network, and some of its simplifications
are deliberate: the protocol gateways and the internal message bus have no
authentication, and the installation listens on `127.0.0.1` only unless you
open it. The Reference Manual's
[Known Limitations](https://johan162.github.io/EduMatcher/books/reference-manual/90-backmatter/020-known-limitations/)
lists them. A report that only restates one of those limitations is not a
vulnerability; a way around a protection the documentation says is there is.

## Supported versions

Only the latest release receives fixes. Check that the problem is still
present there before you report it.

## Reporting a vulnerability

Please report it **privately**, not as a public issue:

1. Open <https://github.com/johan162/EduMatcher/security/advisories/new>
   (the repository's **Security** tab, then **Report a vulnerability**).
2. Describe the problem, the version (`pm-help` prints it on its first line),
   how EduMatcher was installed and configured, and the steps to reproduce
   it.
3. Leave out real API keys, passwords and data directories. If evidence is
   needed, the maintainers will arrange a private way to share it.

The report is visible only to you and the maintainers. You will get an answer
in the advisory, where the fix and its disclosure are agreed with you.

Ordinary bugs, documentation errors and questions go to the public
[issues](https://github.com/johan162/EduMatcher/issues); the
[Reporting a Defect](https://johan162.github.io/EduMatcher/books/architecture-and-development/part-4-developing/060-reporting-a-defect/)
chapter says what to include.
