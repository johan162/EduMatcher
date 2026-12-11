# Market Infrastructure Quiz (`miquiz`)

A small web app for practice and real exams drawn from the question bank of
*How a Financial Exchange Works*. Students take timed exams in the
browser, with autosave and results that point back to the book's chapters.
Teachers manage students, groups, exam profiles and the bank, and get
statistics, reports and certificates.

It is one Python process with an SQLite database, meant for a classroom
network. It runs from the published container image, from the PyPI package, or from a checkout,
and works without internet access.

## Documentation

| Guide | For |
|---|---|
| [Installing](docs/install.md) | Running it from GHCR or natively; the data directory, configuration, HTTPS |
| [Running without a container](docs/install-package.md) | Installing the PyPI package with uv; a Linux service, backups and upgrades |
| [Running a course](docs/operations.md) | Time zone, student accounts and claim codes, privacy notice, backup and restore, upgrades, the end of a course |
| [Admin guide](docs/admin-guide.md) | A one-page tour for teachers |
| [Student guide](docs/student-guide.md) | A one-page tour for students |
| [Developing and releasing](docs/development.md) | Tests, the container image, publishing a release |

## Quick start

With Podman or Docker installed:

```bash
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh | bash
```

It installs the latest release, starts it, asks for the first admin
account and prints the address to open. Afterwards `~/.miquiz/miquiz.sh`
manages it (`status`, `backup`, `upgrade`, …). See
[docs/install.md](docs/install.md).

Without a container, with [uv](https://docs.astral.sh/uv/) (it fetches
Python 3.14 if needed):

```bash
uv tool install edumatcher-miquiz
export MIQUIZ_DATA_DIR=~/miquiz-data
miquiz-admin init && miquiz-admin create-admin --email you@school.se --name "Your Name"
miquiz-srv
```

See [docs/install-package.md](docs/install-package.md).

## Development

```bash
cd miquiz && poetry install --with docs
make test lint run
```

See [docs/development.md](docs/development.md).
