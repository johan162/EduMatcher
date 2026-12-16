# miquiz handbook

**miquiz**, the Market Infrastructure Quiz, is a small web app for practice
and real exams drawn from the question bank of *How a Financial Exchange
Works*. Students take timed exams in the browser, with autosave and results
that point back to the book's chapters. Teachers manage students, groups,
exam profiles and the bank, and get statistics, reports and certificates.

It is one Python process with an SQLite database, meant for a classroom
network. It runs from the published container image, from the PyPI package, or from a checkout,
and works without internet access. With Podman or Docker installed, one
command sets it up:

```bash
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh | bash
```

## The guides

| Guide | For |
|---|---|
| [Installing](install.md) | Running it from GHCR or natively; the data directory, configuration, HTTPS |
| [Running without a container](install-package.md) | Installing the PyPI package with pipx; a Linux service, backups and upgrades |
| [Running a course](operations.md) | Time zone, student accounts and claim codes, privacy notice, backup and restore, upgrades, the end of a course |
| [Admin guide](admin-guide.md) | A one-page tour for teachers |
| [Student guide](student-guide.md) | A one-page tour for students |
| [Developing and releasing](development.md) | Tests, the container image, publishing a release, building this handbook |

## The handbook as a book

<div class="mq-books" markdown>

![The miquiz Handbook cover](downloads/miquiz-handbook-cover.jpg)

<div markdown>

The same guides as one book, for printing or reading offline:

- **PDF, A4:** [light, for printing](downloads/miquiz-handbook_a4.pdf) ·
  [dark, for screens](downloads/miquiz-handbook_dark_a4.pdf)
- **PDF, B5:** [light](downloads/miquiz-handbook_b5.pdf) ·
  [dark, for tablets](downloads/miquiz-handbook_dark_b5.pdf)
- **EPUB:** [for e-readers](downloads/miquiz-handbook.epub)

B5 matches the shape of a 10–11 inch tablet. The dark variants use narrow
margins and are easier on the eyes on screen; the light A4 is laid out for
duplex printing.

</div>
</div>
