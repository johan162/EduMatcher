"""Student CSV parsing and CSV output safety (design §5.2, §10.4)."""

from __future__ import annotations

import pytest

from miquiz.csvio import (
    MAX_BYTES,
    MAX_ROWS,
    CsvError,
    csv_safe,
    parse_students,
    write_csv,
)


def parse(
    text: str, encoding: str = "utf-8"
) -> list[tuple[str, str, tuple[str, ...], str | None]]:
    result = parse_students(text.encode(encoding))
    return [(r.name, r.email, r.groups, r.error) for r in result.rows]


# --- the happy path ---------------------------------------------------------------------


def test_name_email_and_groups() -> None:
    rows = parse(
        "name,email,groups\nAnna Andersson,anna@school.se,A1;B2\nBo Berg,bo@school.se,\n"
    )
    assert rows == [
        ("Anna Andersson", "anna@school.se", ("A1", "B2"), None),
        ("Bo Berg", "bo@school.se", (), None),
    ]


def test_groups_column_is_optional() -> None:
    assert parse("name,email\nAnna,anna@school.se\n") == [
        ("Anna", "anna@school.se", (), None)
    ]


def test_columns_may_come_in_any_order_and_extra_columns_are_ignored() -> None:
    rows = parse(
        "Class,E-mail,Name,Notes\nA1,anna@school.se,Anna,x\n".replace("E-mail", "email")
    )
    assert rows == [("Anna", "anna@school.se", (), None)]


def test_header_is_case_and_space_insensitive() -> None:
    assert parse(" NAME , Email ,Groups\nAnna,anna@school.se,A1\n") == [
        ("Anna", "anna@school.se", ("A1",), None)
    ]


def test_line_numbers_count_the_header() -> None:
    result = parse_students(b"name,email\nAnna,anna@school.se\n\nBo,bo@school.se\n")
    assert [r.line for r in result.rows] == [
        2,
        4,
    ]  # blank line 3 is skipped, not renumbered


def test_emails_are_lower_cased_and_trimmed() -> None:
    assert parse("name,email\nAnna,  Anna@School.SE \n")[0][1] == "anna@school.se"


# --- delimiter, BOM, encoding ----------------------------------------------------------------


def test_semicolon_delimiter_is_detected() -> None:
    result = parse_students(b"name;email;groups\nAnna;anna@school.se;A1\n")
    assert result.delimiter == ";"
    assert [(r.name, r.email, r.groups) for r in result.rows] == [
        ("Anna", "anna@school.se", ("A1",))
    ]


def test_semicolon_files_keep_groups_in_one_quoted_field() -> None:
    result = parse_students(b'name;email;groups\nAnna;anna@school.se;"A1;B2"\n')
    assert result.rows[0].groups == ("A1", "B2")


def test_comma_is_the_default_delimiter() -> None:
    assert parse_students(b"name,email\nAnna,a@b.se\n").delimiter == ","


def test_bom_is_tolerated() -> None:
    assert parse("\ufeffname,email\nAnna,anna@school.se\n")[0][0] == "Anna"
    assert (
        parse_students(b"\xef\xbb\xbfname,email\nAnna,anna@school.se\n").rows[0].name
        == "Anna"
    )


def test_crlf_and_cr_line_endings() -> None:
    assert len(parse("name,email\r\nAnna,a@b.se\r\nBo,b@b.se\r\n")) == 2
    assert len(parse("name,email\rAnna,a@b.se\rBo,b@b.se\r")) == 2


def test_quoted_fields_with_commas_and_quotes() -> None:
    rows = parse(
        'name,email\n"Andersson, Anna",anna@school.se\n"Anna ""AA"" B",b@school.se\n'
    )
    assert [r[0] for r in rows] == ["Andersson, Anna", 'Anna "AA" B']


def test_non_ascii_names() -> None:
    assert parse("name,email\nÅsa Öberg,asa@skola.se\n")[0][0] == "Åsa Öberg"


def test_latin_1_is_refused_with_a_clear_message() -> None:
    with pytest.raises(CsvError, match="UTF-8"):
        parse_students("name,email\nÅsa,asa@skola.se\n".encode("latin-1"))


# --- file-level errors ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "match"),
    [
        (b"", "empty"),
        (b"\n\n", "empty"),
        (b"name,email\n", "no student rows"),
        (b"name\nAnna\n", "name and email"),
        (b"email,groups\na@b.se,A\n", "name and email"),
        (b"Anna,anna@school.se\nBo,bo@school.se\n", "name and email"),
        (b"name,email\nAnna,a@b.se\x00\n", "binary"),
    ],
)
def test_file_level_errors(data: bytes, match: str) -> None:
    with pytest.raises(CsvError, match=match):
        parse_students(data)


def test_size_limit() -> None:
    with pytest.raises(CsvError, match="1 MB"):
        parse_students(b"x" * (MAX_BYTES + 1))


def test_row_limit() -> None:
    body = "".join(f"S{i},s{i}@school.se\n" for i in range(MAX_ROWS + 1))
    with pytest.raises(CsvError, match="5,000"):
        parse_students(("name,email\n" + body).encode())


def test_exactly_the_row_limit_is_fine() -> None:
    body = "".join(f"S{i},s{i}@school.se\n" for i in range(MAX_ROWS))
    assert len(parse_students(("name,email\n" + body).encode()).rows) == MAX_ROWS


def test_a_malformed_quote_is_a_file_error_not_a_crash() -> None:
    with pytest.raises(CsvError, match="line"):
        parse_students(b'name,email\n"Anna,anna@school.se\nBo,bo@school.se\n')


# --- row-level errors -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        (",anna@school.se", "name is missing"),
        ("   ,anna@school.se", "name is missing"),
        ("Anna,", "e-mail is missing"),
        ("Anna,not-an-email", "not a valid e-mail"),
        ("Anna,anna@school", "not a valid e-mail"),
        ("Anna,a b@school.se", "not a valid e-mail"),
        (f"{'x' * 101},anna@school.se", "name is longer than 100"),
        ("Ann\x07a,anna@school.se", "control character"),
        ("Anna,anna@school.se,\x01grp", "control character"),
        (f"Anna,anna@school.se,{'g' * 61}", "group name is longer than 60"),
        (
            "Anna,anna@school.se," + ";".join(f"g{i}" for i in range(21)),
            "more than 20 groups",
        ),
    ],
)
def test_invalid_rows_say_why(line: str, reason: str) -> None:
    [(_, _, _, error)] = parse("name,email,groups\n" + line + "\n")
    assert error is not None and reason in error


def test_one_bad_row_does_not_hide_the_good_ones() -> None:
    rows = parse("name,email\nAnna,anna@school.se\n,bad\nBo,bo@school.se\n")
    assert [r[3] is None for r in rows] == [True, False, True]


def test_duplicate_email_inside_the_file_is_flagged_on_the_later_row() -> None:
    rows = parse(
        "name,email\nAnna,anna@school.se\nBo,bo@school.se\nAnna B,ANNA@school.se\n"
    )
    assert rows[0][3] is None and rows[1][3] is None
    assert (
        rows[2][3] is not None and "line 2" in rows[2][3] and "duplicate" in rows[2][3]
    )


def test_an_invalid_first_row_does_not_make_a_later_duplicate_look_new() -> None:
    rows = parse("name,email\n,anna@school.se\nAnna,anna@school.se\n")
    assert (
        rows[0][3] is not None and rows[1][3] is None
    )  # only valid rows claim an address


def test_group_names_are_trimmed_deduplicated_and_blanks_dropped() -> None:
    rows = parse("name,email,groups\nAnna,anna@school.se, A1 ;;a1; B2 ;\n")
    assert rows[0][2] == ("A1", "B2")  # the first spelling wins, case-insensitively


def test_formula_like_names_are_kept_verbatim() -> None:
    rows = parse(
        "name,email\n=cmd|' /C calc'!A0,anna@school.se\n@SUM(1),bo@school.se\n+1,cy@school.se\n"
    )
    assert [r[0] for r in rows] == ["=cmd|' /C calc'!A0", "@SUM(1)", "+1"]
    assert all(r[3] is None for r in rows)


def test_html_in_names_is_kept_verbatim_for_the_template_to_escape() -> None:
    assert (
        parse("name,email\n<script>alert(1)</script>,anna@school.se\n")[0][0]
        == "<script>alert(1)</script>"
    )


# --- writing CSV ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cell", ["=1+1", "+1", "-1+1", "-1e3", "@x", "\tx", "\rx", "=cmd|' /C calc'!A0"]
)
def test_csv_safe_prefixes_formula_starters(cell: str) -> None:
    assert csv_safe(cell) == "'" + cell


@pytest.mark.parametrize("cell", ["Anna", "a=b", "1+1", "x-y", "", "'quoted", "Åsa"])
def test_csv_safe_leaves_ordinary_cells(cell: str) -> None:
    assert csv_safe(cell) == cell


def test_write_csv_has_a_bom_headers_and_guarded_cells() -> None:
    data = write_csv(
        ["name", "email"], [["=evil", "a@b.se"], ["Anna, A", 'say "hi"']], delimiter=","
    )
    assert data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    assert text.splitlines() == [
        "name,email",
        "'=evil,a@b.se",
        '"Anna, A","say ""hi"""',
    ]


def test_write_csv_honours_the_delimiter() -> None:
    text = write_csv(["a", "b"], [["1", "2;3"]], delimiter=";").decode("utf-8-sig")
    assert text.splitlines() == ["a;b", '1;"2;3"']


def test_write_csv_rejects_a_bad_delimiter() -> None:
    with pytest.raises(ValueError):
        write_csv(["a"], [], delimiter="||")


def test_what_we_write_we_can_read_back() -> None:
    data = write_csv(
        ["name", "email", "groups"],
        [["Anna", "anna@school.se", "A1;B2"]],
        delimiter=";",
    )
    result = parse_students(data)
    assert result.delimiter == ";" and result.rows[0].groups == ("A1", "B2")


@pytest.mark.parametrize("cell", ["-1", "-0.250", "12", "0.5"])
def test_csv_safe_leaves_plain_numbers(cell: str) -> None:
    # A plain number cannot be a formula; guarding it turns it into text.
    assert csv_safe(cell) == cell
