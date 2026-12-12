"""Reading the student CSV and writing safe CSV downloads (design §5.2, §10.4).

Reading is strict about the file and forgiving about spreadsheets: a BOM,
CRLF, either delimiter and extra columns are accepted, but a file that is not
UTF-8, not CSV, too big, or has no ``name`` and ``email`` header is refused
whole, with a message. A bad *row* never refuses the file: it is returned
with its reason, so the preview can show every problem at once.

Writing guards against formula injection. A cell that starts with ``=``,
``+``, ``-``, ``@``, a tab or a carriage return is prefixed with an
apostrophe, because a spreadsheet would otherwise run it as a formula; a
plain number (``-0.250``) is left as it is. The
text of a name or a group is *not* altered on the way in: it is stored as
typed and escaped when it is shown or exported.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

from miquiz.repo.users import InvalidEmail, normalise_email

MAX_BYTES = 1_000_000  # "1 MB" in messages
MAX_ROWS = 5000
MAX_NAME = 100
MAX_GROUP_NAME = 60
MAX_GROUPS_PER_STUDENT = 20

_NAME_COLUMNS = {"name"}
_EMAIL_COLUMNS = {"email", "e-mail"}
_GROUP_COLUMNS = {"groups", "group"}
_FORMULA_STARTERS = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?")


class CsvError(ValueError):
    """The whole file is refused; the message says why and what to do."""


@dataclass(frozen=True)
class StudentRow:
    line: int  # 1-based line in the file where the record starts (header = 1)
    name: str
    email: str  # lower-cased and trimmed when valid, as typed otherwise
    groups: tuple[str, ...]
    error: str | None  # None for a usable row


@dataclass(frozen=True)
class ParsedCsv:
    rows: list[StudentRow]
    delimiter: str


def _has_control_character(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def _detect_delimiter(header_line: str) -> str:
    return ";" if header_line.count(";") > header_line.count(",") else ","


def _split_groups(cell: str) -> tuple[str, ...]:
    """Group names from one cell: trimmed, blanks dropped, repeats merged
    ignoring case (the first spelling wins)."""
    seen: dict[str, str] = {}
    for part in cell.split(";"):
        name = part.strip()
        if name and name.casefold() not in seen:
            seen[name.casefold()] = name
    return tuple(seen.values())


def _check_row(
    name: str, email: str, groups: tuple[str, ...]
) -> tuple[str, str | None]:
    """Return the cleaned e-mail and the first problem found, if any."""
    if not name:
        return email, "name is missing"
    if len(name) > MAX_NAME:
        return email, f"name is longer than {MAX_NAME} characters"
    if _has_control_character(name) or any(_has_control_character(g) for g in groups):
        return email, "contains a control character"
    if not email:
        return email, "e-mail is missing"
    try:
        email = normalise_email(email)
    except InvalidEmail:
        return email, "not a valid e-mail address"
    if _has_control_character(email):
        return email, "contains a control character"
    if any(len(g) > MAX_GROUP_NAME for g in groups):
        return email, f"a group name is longer than {MAX_GROUP_NAME} characters"
    if len(groups) > MAX_GROUPS_PER_STUDENT:
        return email, f"more than {MAX_GROUPS_PER_STUDENT} groups"
    return email, None


def parse_students(data: bytes) -> ParsedCsv:
    """Parse ``name,email[,groups]`` with a header row. Raises ``CsvError``."""
    if len(data) > MAX_BYTES:
        raise CsvError("The file is larger than 1 MB. Split it into smaller files.")
    if b"\x00" in data:
        raise CsvError("The file looks binary, not like a CSV text file.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvError(
            "The file is not UTF-8 text. In your spreadsheet, save it as "
            '"CSV UTF-8".'
        ) from None
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    header_line = next((ln for ln in lines if ln.strip()), None)
    if header_line is None:
        raise CsvError("The file is empty.")
    delimiter = _detect_delimiter(header_line)

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        header: list[str] | None = None
        columns: dict[str, int] = {}
        rows: list[StudentRow] = []
        first_line_of: dict[str, int] = {}
        while True:
            before = reader.line_num
            try:
                record = next(reader)
            except StopIteration:
                break
            if not any(cell.strip() for cell in record):
                continue  # a blank line
            start = before + 1
            if header is None:
                header = [cell.strip().casefold() for cell in record]
                for index, label in enumerate(header):
                    for wanted, aliases in (
                        ("name", _NAME_COLUMNS),
                        ("email", _EMAIL_COLUMNS),
                        ("groups", _GROUP_COLUMNS),
                    ):
                        if label in aliases and wanted not in columns:
                            columns[wanted] = index
                if "name" not in columns or "email" not in columns:
                    raise CsvError(
                        "The first row must be a header with the columns name and "
                        "email (and optionally groups)."
                    )
                continue
            if len(rows) >= MAX_ROWS:
                raise CsvError(
                    f"The file has more than {MAX_ROWS:,} rows. Split it up."
                )

            def cell(column: str, record: list[str] = record) -> str:
                index = columns.get(column)
                return (
                    record[index].strip()
                    if index is not None and index < len(record)
                    else ""
                )

            name = cell("name")
            groups = _split_groups(cell("groups"))
            email, problem = _check_row(name, cell("email"), groups)
            if problem is None and email in first_line_of:
                problem = f"duplicate of the e-mail on line {first_line_of[email]}"
            if problem is None:
                first_line_of[email] = start
            rows.append(StudentRow(start, name, email, groups, problem))
    except csv.Error as exc:
        raise CsvError(
            f"The file is not valid CSV near line {reader.line_num}: {exc}."
        ) from None
    if header is None:
        raise CsvError("The file is empty.")
    if not rows:
        raise CsvError("The file has a header but no student rows.")
    return ParsedCsv(rows=rows, delimiter=delimiter)


def csv_safe(cell: str) -> str:
    """Stop a spreadsheet from running ``cell`` as a formula. A plain number
    such as ``-0.250`` cannot be one and is left alone, so it stays a number."""
    if _PLAIN_NUMBER.fullmatch(cell):
        return cell
    return "'" + cell if cell.startswith(_FORMULA_STARTERS) else cell


def write_csv(header: list[str], rows: list[list[str]], *, delimiter: str) -> bytes:
    """UTF-8 CSV with a BOM (so Excel opens it correctly) and guarded cells."""
    if delimiter not in (",", ";"):
        raise ValueError("the delimiter must be ',' or ';'")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow([csv_safe(c) for c in header])
    for row in rows:
        writer.writerow([csv_safe(c) for c in row])
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
