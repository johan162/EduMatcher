"""The fast line splitter shared by the re-run and sim-forensics (WP-AUD07)."""

from __future__ import annotations

from pathlib import Path

from edumatcher.audit.rawlines import lines

_TS = "2026-07-08T09:30:00.123+00:00"


def _one(tmp_path: Path, raw: str) -> tuple[str, int | None, int | None]:
    log = tmp_path / "audit.log"
    log.write_text(raw + "\n", encoding="utf-8")
    (line,) = list(lines([log]))
    return line.chain, line.seq, line.eseq


def test_a_line_without_a_chain_has_an_empty_chain(tmp_path: Path) -> None:
    """C11: rfind's -1 used to turn into meta[5:], a garbage chain."""
    assert _one(tmp_path, f"[{_TS}] [order.new] [seq=1 eseq=2 msg=M] {{}}") == (
        "",
        1,
        2,
    )


def test_a_line_with_a_chain_keeps_it(tmp_path: Path) -> None:
    raw = f"[{_TS}] [order.new] [seq=1 eseq=2 msg=M cause=C chain=CH] {{}}"
    assert _one(tmp_path, raw) == ("CH", 1, 2)


def test_a_line_keeps_its_message_id_and_its_origin_time(tmp_path: Path) -> None:
    """X82 (WP-MN34): the envelope's ULID is when the publisher minted the
    message; the line's time is when pm-audit wrote it, up to ~1 s later."""
    from edumatcher.audit.rawlines import iso_ns, origin_ns

    msg = "01M9VCP1YWJTJ4TFWW9WX7MD0X"  # minted 2026-12-14T23:02:27.036Z
    raw = f"[2026-12-14T23:02:28.625+00:00] [order.cancel] [seq=9 eseq=18574 msg={msg} chain={msg}] {{}}"  # fmt: skip
    log = tmp_path / "audit.log"
    log.write_text(raw + "\n", encoding="utf-8")
    (line,) = list(lines([log]))
    assert line.msg == msg
    assert origin_ns(line) == iso_ns("2026-12-14T23:02:27.036Z")


def test_an_id_that_is_no_publishers_clock_falls_back_to_the_write_time(
    tmp_path: Path,
) -> None:
    """A hand-made id (as the test recorders write) or a skewed host's."""
    from edumatcher.audit.rawlines import iso_ns, origin_ns

    for msg in ("00000000000000000000000001", "M1"):
        log = tmp_path / "audit.log"
        log.write_text(f"[{_TS}] [order.new] [seq=1 eseq=2 msg={msg}] {{}}\n", encoding="utf-8")  # fmt: skip
        (line,) = list(lines([log]))
        assert origin_ns(line) == iso_ns(_TS)


def test_a_line_without_a_message_id_falls_back_to_its_write_time(
    tmp_path: Path,
) -> None:
    from edumatcher.audit.rawlines import iso_ns, origin_ns

    log = tmp_path / "audit.log"
    log.write_text(f"[{_TS}] [order.new] [seq=1 eseq=2] {{}}\n", encoding="utf-8")
    (line,) = list(lines([log]))
    assert line.msg == ""
    assert origin_ns(line) == iso_ns(_TS)
