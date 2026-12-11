# Market Infrastructure Quiz (`miquiz`)

A small web app for practice and real exams drawn from the question bank of
*How a Financial Exchange Works*. Students take timed exams in the
browser, with autosave and results that point back to the book's chapters.
Teachers manage students, groups, exam profiles and the bank, and get
statistics, reports and certificates.

It is one Python process with an SQLite database, meant for a classroom
network. It runs from the published container image or from a checkout,
and works without internet access.

## Documentation

| Guide | For |
|---|---|
| [Installing](docs/install.md) | Running it from GHCR or natively; the data directory, configuration, HTTPS |
| [Running a course](docs/operations.md) | Time zone, student accounts and claim codes, privacy notice, backup and restore, upgrades, the end of a course |
| [Admin guide](docs/admin-guide.md) | A one-page tour for teachers |
| [Student guide](docs/student-guide.md) | A one-page tour for students |
| [Developing and releasing](docs/development.md) | Tests, the container image, publishing a release |

## Quick start (container)

```bash
curl -fsSLO https://raw.githubusercontent.com/johan162/EduMatcher/miquiz-v1.0.0/miquiz/compose.yaml
echo "MIQUIZ_TAG=1.0.0" > .env
mkdir miquiz-data && podman unshare chown 10001:10001 miquiz-data   # see docs/install.md
podman compose up -d
podman compose exec miquiz miquiz-admin create-admin --email t@school.se --name "Teacher"
```

Then open `http://<server>:8700`.

## Development

```bash
cd miquiz && poetry install
make test lint run
```

See [docs/development.md](docs/development.md).
