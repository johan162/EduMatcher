from __future__ import annotations

import errno
import logging
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import zmq

from edumatcher.audit.main import AuditProcess, main
from edumatcher.audit.writer import AuditFile
from edumatcher.models.envelope import Envelope
from tests.conftest import opened


class _FakeSub:
    def __init__(self, frame_count: int) -> None:
        self._remaining = frame_count
        self.closed = False

    def recv_multipart(self) -> list[bytes]:
        if self._remaining <= 0:
            raise AssertionError("recv_multipart called with no frames left")
        self._remaining -= 1
        return [b"topic", b"payload"]

    def poll(self, timeout: int) -> int:
        _ = timeout
        return 1 if self._remaining else 0

    def close(self) -> None:
        self.closed = True


class _PollerWithNEvents:
    """``events`` polls that find ``sub`` readable, then one that stops
    ``proc`` (as a SIGTERM would)."""

    def __init__(self, sub: Any, events: int, proc: AuditProcess) -> None:
        self._sub = sub
        self._events = events
        self._proc = proc

    def register(self, _sock: Any, _mask: int) -> None:
        return None

    def poll(self, timeout: int) -> list[tuple[Any, int]]:
        _ = timeout
        if self._events > 0:
            self._events -= 1
            return [(self._sub, zmq.POLLIN)]
        self._proc._running = False
        return []


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_receive_buffers_and_flushes_audit_lines(tmp_path: Path) -> None:
    """Intent: audit should persist every decodable message line with topic and payload."""
    fake_sub = _FakeSub(frame_count=2)
    log_path = tmp_path / "audit.log"

    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=fake_sub),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=log_path, to_terminal=False, buffer_size=100)
        opened(proc._file)

    with (
        patch(
            "edumatcher.audit.main.zmq.Poller",
            return_value=_PollerWithNEvents(fake_sub, events=2, proc=proc),
        ),
        patch(
            "edumatcher.audit.main.decode",
            side_effect=[
                ("trade.executed", {"symbol": "AAPL", "price": 100.5}),
                ("order.fill.GW01", {"order_id": "ORD-1", "fill_qty": 5}),
            ],
        ),
    ):
        proc._eod_seen = True  # the exit's drain has nothing to wait for
        proc._receive()

    proc._flush_buffer()

    contents = log_path.read_text(encoding="utf-8")
    assert "[trade.executed]" in contents
    assert '"symbol": "AAPL"' in contents
    assert "[order.fill.GW01]" in contents
    assert '"order_id": "ORD-1"' in contents


def test_audit_subscriber_receive_hwm_is_at_least_twenty_thousand(
    tmp_path: Path,
) -> None:
    with patch("edumatcher.audit.main.make_replier"):
        proc = AuditProcess(log_path=tmp_path / "audit.log", to_terminal=False)
        opened(proc._file)
        opened(proc.sub)

    rcvhwm = proc.sub.getsockopt(zmq.RCVHWM)
    assert isinstance(rcvhwm, int)
    assert rcvhwm >= 20_000


def test_terminal_prints_each_line_before_the_flush(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Intent: --terminal shows an event when it arrives, not flush_interval later."""
    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=_FakeSub(0)),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=tmp_path / "audit.log", to_terminal=True)
        opened(proc._file)

    proc._add_to_buffer("2026-11-13", "[trade.executed] {}")

    assert capsys.readouterr().out == "[trade.executed] {}\n"
    proc._flush_buffer()
    assert capsys.readouterr().out == ""


def test_receive_survives_decode_errors_and_continues(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Intent: one malformed frame must not kill auditing for subsequent valid frames."""
    fake_sub = _FakeSub(frame_count=2)
    log_path = tmp_path / "audit.log"

    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=fake_sub),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=log_path, to_terminal=False, buffer_size=100)
        opened(proc._file)

    with (
        patch(
            "edumatcher.audit.main.zmq.Poller",
            return_value=_PollerWithNEvents(fake_sub, events=2, proc=proc),
        ),
        patch(
            "edumatcher.audit.main.decode",
            side_effect=[
                ValueError("bad frame"),
                ("trade.executed", {"symbol": "MSFT", "price": 410.0}),
            ],
        ),
        caplog.at_level(logging.WARNING),
    ):
        proc._eod_seen = True  # the exit's drain has nothing to wait for
        proc._receive()

    proc._flush_buffer()

    contents = log_path.read_text(encoding="utf-8")
    assert "[trade.executed]" in contents
    assert '"symbol": "MSFT"' in contents
    assert "failed to decode message" in caplog.text


def test_a_stop_drains_until_the_engines_eod(tmp_path: Path) -> None:
    """X34: the teardown's SIGTERM arrived while the engine was still
    publishing its EOD checkpoint round, and the trail kept one checkpoint
    of 300. A stopped loop now reads on until the engine's last message,
    ``system.eod``."""
    fake_sub = _FakeSub(frame_count=3)
    log_path = tmp_path / "audit.log"

    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=fake_sub),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=log_path, to_terminal=False, buffer_size=100)
        opened(proc._file)

    with (
        # The SIGTERM ends the loop before any frame is read.
        patch(
            "edumatcher.audit.main.zmq.Poller",
            return_value=_PollerWithNEvents(fake_sub, events=0, proc=proc),
        ),
        patch(
            "edumatcher.audit.main.decode",
            side_effect=[
                ("system.book_checkpoint.AAPL", {"symbol": "AAPL"}),
                ("system.book_checkpoint.MSFT", {"symbol": "MSFT"}),
                ("system.eod", {"books": []}),
            ],
        ),
    ):
        proc._receive()

    proc._flush_buffer()

    contents = log_path.read_text(encoding="utf-8")
    assert contents.count("[system.book_checkpoint.") == 2
    assert "[system.eod]" in contents


# ---------------------------------------------------------------------------
# _topic_family static method — all branches (lines 235-274)
# ---------------------------------------------------------------------------


class TestTopicFamily:
    """Every branch of _topic_family must return the correct family string."""

    @pytest.mark.parametrize(
        "topic, expected",
        [
            ("book.snapshot.AAPL", "book"),
            ("book.depth.AAPL", "book"),
            ("order.new", "order"),
            ("order.ack.GW1", "order"),
            ("quote.new", "quote"),
            ("quote.ack.GW1", "quote"),
            ("combo.new", "combo"),
            ("combo.ack.GW1", "combo"),
            ("oco.new", "oco"),
            ("oco.ack.GW1", "oco"),
            ("trade.executed", "trade"),
            ("session.state", "session"),
            ("session.transition", "session"),
            ("system.symbols", "system"),
            ("system.eod", "system"),
            ("risk.kill_switch", "risk"),
            ("risk.symbol_halt.GW1", "risk"),
            ("log.event", "other"),
            ("index.value", "other"),
            ("completely.unknown.topic", "other"),
        ],
    )
    def test_all_families(self, topic: str, expected: str, tmp_path: Path) -> None:
        from unittest.mock import patch

        with (
            patch("edumatcher.audit.main.make_subscriber"),
            patch("edumatcher.audit.main.make_replier"),
        ):
            proc = AuditProcess(log_path=tmp_path / "a.log", to_terminal=False)
            opened(proc._file)
        assert proc._topic_family(topic) == expected


# ---------------------------------------------------------------------------
# _add_to_buffer: overflow triggers immediate flush (lines 306-308)
# ---------------------------------------------------------------------------


def test_add_to_buffer_flushes_on_overflow(tmp_path: Path) -> None:
    """When buffer reaches buffer_size the flush must happen immediately."""
    from unittest.mock import patch

    log_path = tmp_path / "overflow.log"

    with (
        patch("edumatcher.audit.main.make_subscriber"),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=log_path, to_terminal=False, buffer_size=3)
        opened(proc._file)

    for i in range(3):
        proc._add_to_buffer("2026-10-24", f"line {i}")

    # After reaching buffer_size, the buffer should have been flushed.
    assert log_path.read_text(encoding="utf-8").count("line") == 3


def test_flush_buffer_is_idempotent_on_empty(tmp_path: Path) -> None:
    """Calling _flush_buffer when the buffer is empty must be a safe no-op."""
    from unittest.mock import patch

    log_path = tmp_path / "empty.log"
    with (
        patch("edumatcher.audit.main.make_subscriber"),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=log_path, to_terminal=False)
        opened(proc._file)

    proc._flush_buffer()  # Buffer already empty — should not raise.
    # No output written for an empty flush.
    assert not log_path.exists() or log_path.read_text() == ""


# ---------------------------------------------------------------------------
# Health REP socket
# ---------------------------------------------------------------------------


class _FakeReplier:
    def __init__(self) -> None:
        self.sent: list[bytes] = []
        self.closed = False

    def recv(self) -> bytes:
        return b"ping"

    def send(self, data: bytes) -> None:
        self.sent.append(data)

    def close(self) -> None:
        self.closed = True


def test_receive_answers_health_ping_with_utc_timestamp(tmp_path: Path) -> None:
    """Intent: the health ping is answered from the receive loop itself, so a
    reply proves that loop is pumping."""
    from datetime import datetime

    fake_sub = _FakeSub(frame_count=0)
    fake_rep = _FakeReplier()
    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=fake_sub),
        patch("edumatcher.audit.main.make_replier", return_value=fake_rep),
    ):
        proc = AuditProcess(log_path=tmp_path / "audit.log", to_terminal=False)
        opened(proc._file)

    with patch(
        "edumatcher.audit.main.zmq.Poller",
        return_value=_PollerWithNEvents(fake_rep, events=1, proc=proc),
    ):
        proc._eod_seen = True  # the exit's drain has nothing to wait for
        proc._receive()

    assert len(fake_rep.sent) == 1
    assert datetime.fromisoformat(fake_rep.sent[0].decode()).tzinfo is not None


def test_rotation_defaults_to_10_mb(tmp_path: Path) -> None:
    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=_FakeSub(0)),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=tmp_path / "audit.log", to_terminal=False)
        opened(proc._file)

    assert proc._file._max_bytes == 10 * 1024 * 1024


def test_part_size_is_configurable(tmp_path: Path) -> None:
    """Intent: a long simulation must be able to use bigger parts."""
    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=_FakeSub(0)),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(
            log_path=tmp_path / "audit.log",
            to_terminal=False,
            max_file_mb=256,
        )
        opened(proc._file)

    assert proc._file._max_bytes == 256 * 1024 * 1024


@pytest.mark.parametrize(
    "argv, message",
    [
        (["--max-file-mb", "0"], "--max-file-mb must be at least 1"),
    ],
)
def test_main_rejects_non_positive_rotation_options(
    argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with (
        patch("sys.argv", ["pm-audit", "--log-target", "stdout", *argv]),
        patch("edumatcher.audit.main.AuditProcess") as process,
        pytest.raises(SystemExit),
    ):
        main()

    process.assert_not_called()
    assert message in capsys.readouterr().err


def test_failed_health_socket_setup_closes_the_subscriber(tmp_path: Path) -> None:
    fake_sub = _FakeSub(frame_count=0)
    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=fake_sub),
        patch(
            "edumatcher.audit.main.make_replier",
            side_effect=zmq.ZMQError(errno.EADDRINUSE),
        ),
        patch.object(
            AuditFile, "close", autospec=True, side_effect=AuditFile.close
        ) as file_close,
        pytest.raises(zmq.ZMQError),
    ):
        AuditProcess(log_path=tmp_path / "audit.log", to_terminal=False)

    assert fake_sub.closed is True
    file_close.assert_called_once()


def _record(proc: AuditProcess, topic: str, eseq: int | None) -> None:
    """Feed the recorder one message carrying engine sequence *eseq*."""
    proc.sub = _FakeSub(frame_count=1)
    with (
        patch("edumatcher.audit.main.decode", return_value=(topic, {})),
        patch("edumatcher.audit.main.decode_sequence", return_value=1),
        patch("edumatcher.audit.main.decode_envelope", return_value=None),
        patch("edumatcher.audit.main.decode_publisher_sequence", return_value=eseq),
    ):
        proc._receive_one_message()


def _samples(proc: AuditProcess) -> dict[str, float]:
    return {s.name: s.value for s in proc.metric_samples()}


class TestMissedMessages:
    """The recorder counts what it can prove it missed: a jump in eseq."""

    def _proc(self, tmp_path: Path) -> AuditProcess:
        with (
            patch("edumatcher.audit.main.make_subscriber", return_value=_FakeSub(0)),
            patch("edumatcher.audit.main.make_replier"),
        ):
            proc = AuditProcess(log_path=tmp_path / "audit.log", to_terminal=False)
        opened(proc._file)
        return proc

    def test_a_dense_stream_misses_nothing(self, tmp_path: Path) -> None:
        proc = self._proc(tmp_path)
        for eseq in (1, 2, 3):
            _record(proc, "trade.executed", eseq)
        assert _samples(proc)["audit.missed_messages"] == 0

    def test_a_jump_counts_the_messages_in_the_hole(self, tmp_path: Path) -> None:
        proc = self._proc(tmp_path)
        for eseq in (1, 2, 7):
            _record(proc, "trade.executed", eseq)
        assert _samples(proc)["audit.missed_messages"] == 4

    def test_trades_lost_just_before_the_engine_stopped_are_counted(
        self, tmp_path: Path
    ) -> None:
        """For-Later L022 (WP-FL04): system.eod is on the same publisher-wide
        sequence, so the run's last trades lost before it show as a jump --
        unlike a per-topic or trade-id check, which needs a later trade."""
        proc = self._proc(tmp_path)
        for eseq in (1, 2, 3):
            _record(proc, "trade.executed", eseq)
        _record(proc, "system.eod", 6)  # trades 4 and 5 never arrived
        assert _samples(proc)["audit.missed_messages"] == 2

    def test_a_restart_of_the_engine_is_not_a_miss(self, tmp_path: Path) -> None:
        proc = self._proc(tmp_path)
        for eseq in (1, 2, 3):
            _record(proc, "trade.executed", eseq)
        _record(proc, "system.startup", 1)
        _record(proc, "trade.executed", 2)
        assert _samples(proc)["audit.missed_messages"] == 0
        assert _samples(proc)["audit.sequence_discontinuities"] == 0

    def test_a_line_without_eseq_is_ignored(self, tmp_path: Path) -> None:
        proc = self._proc(tmp_path)
        _record(proc, "trade.executed", 5)
        _record(proc, "trade.executed", None)
        _record(proc, "trade.executed", 6)
        assert _samples(proc)["audit.missed_messages"] == 0

    @pytest.mark.parametrize("next_eseq", [2, 100], ids=["decrease", "repeat"])
    def test_unannounced_sequence_discontinuity_is_reported(
        self, tmp_path: Path, next_eseq: int
    ) -> None:
        proc = self._proc(tmp_path)
        _record(proc, "trade.executed", 100)
        _record(proc, "trade.executed", next_eseq)

        samples = _samples(proc)
        assert samples["audit.missed_messages"] == 0
        assert samples["audit.sequence_discontinuities"] == 1


def test_feed_lag_reports_the_oldest_message_of_the_interval(tmp_path: Path) -> None:
    """How far the trail runs behind the publishers: the age of the oldest
    message recorded since the previous sample, from its ULID msg_id."""
    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=_FakeSub(0)),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=tmp_path / "audit.log", to_terminal=False)
    opened(proc._file)
    b32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    now_ms = int(time.time() * 1000)
    assert _samples(proc)["audit.feed_lag_ms"] == 0
    for age in (5_000, 1_000):
        ms = now_ms - age
        ulid = "".join(b32[(ms >> (5 * (9 - i))) & 31] for i in range(10)) + "0" * 16
        proc.sub = _FakeSub(frame_count=1)
        env = Envelope.from_frame(f"{ulid}||".encode())
        with (
            patch("edumatcher.audit.main.decode", return_value=("trade.executed", {})),
            patch("edumatcher.audit.main.decode_envelope", return_value=env),
        ):
            proc._receive_one_message()
    assert 5_000 <= _samples(proc)["audit.feed_lag_ms"] < 6_000
    assert _samples(proc)["audit.feed_lag_ms"] == 0


def test_feed_lag_leaves_out_the_commands_the_engine_echoes(tmp_path: Path) -> None:
    """WP-HPL06: an echoed command keeps its gateway's msg id, so its age
    includes the engine's input queue, which is not pm-audit's delay."""
    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=_FakeSub(0)),
        patch("edumatcher.audit.main.make_replier"),
    ):
        proc = AuditProcess(log_path=tmp_path / "audit.log", to_terminal=False)
    opened(proc._file)
    b32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    ms = int(time.time() * 1000) - 3_000
    ulid = "".join(b32[(ms >> (5 * (9 - i))) & 31] for i in range(10)) + "0" * 16
    env = Envelope.from_frame(f"{ulid}||".encode())
    for topic in ("order.new", "risk.symbol_halt"):
        proc.sub = _FakeSub(frame_count=1)
        with (
            patch("edumatcher.audit.main.decode", return_value=(topic, {})),
            patch("edumatcher.audit.main.decode_envelope", return_value=env),
        ):
            proc._receive_one_message()
    assert proc._records == 2
    assert _samples(proc)["audit.feed_lag_ms"] == 0


# ---------------------------------------------------------------------------
# WP-AUD04: a write error is counted as one, and a dead loop ends the process
# ---------------------------------------------------------------------------


def _quiet_process(tmp_path: Path, **kwargs: Any) -> AuditProcess:
    with (
        patch("edumatcher.audit.main.make_subscriber", return_value=_FakeSub(0)),
        patch("edumatcher.audit.main.make_replier"),
    ):
        return AuditProcess(
            log_path=tmp_path / "audit.log", to_terminal=False, **kwargs
        )


class _StoppingPoller:
    """Returns nothing ``polls`` times, then stops the process."""

    def __init__(self, proc: AuditProcess, polls: int, before: Any = None) -> None:
        self._proc = proc
        self._polls = polls
        self._before = before
        self.count = 0

    def register(self, _sock: Any, _mask: int) -> None:
        return None

    def poll(self, timeout: int) -> dict[Any, int]:
        _ = timeout
        self.count += 1
        if self._before is not None:
            self._before(self.count)
        if self.count >= self._polls:
            self._proc._running = False
        return {}


def _all_text(root: Path) -> str:
    """Every line written: the day parts, then the active file."""
    files = [*sorted((root / "audit").glob("*.log")), root / "audit.log"]
    return "".join(p.read_text() for p in files if p.exists())


def _metric(proc: AuditProcess, name: str) -> float:
    return next(s.value for s in proc.metric_samples() if s.name == name)


class TestWriteErrors:
    def test_a_failing_day_check_flush_is_a_write_error_and_the_loop_lives(
        self, tmp_path: Path
    ) -> None:
        proc = _quiet_process(tmp_path)
        proc._add_to_buffer("2026-10-24", "[x] a")
        real = proc._close_ended_day
        calls = {"n": 0}

        def failing_once() -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError(errno.ENOSPC, "No space left on device")
            real()

        proc._close_ended_day = failing_once
        # The closed day would start a real archiver, compressing the part
        # this test reads and outliving it.
        proc._start_archiver = lambda: None
        # Every poll is a due day check.
        poller = _StoppingPoller(
            proc, 3, before=lambda _n: setattr(proc, "_last_day_check", 0.0)
        )
        with patch("edumatcher.audit.main.zmq.Poller", return_value=poller):
            proc._eod_seen = True
            proc._receive()
        assert poller.count == 3  # the loop went on after the error
        assert _metric(proc, "audit.write_errors") == 1
        assert _metric(proc, "audit.decode_errors") == 0
        proc._flush_buffer()
        proc._file.close()
        # The day check that worked closed 2026-10-24 into a day part.
        assert _all_text(tmp_path).count("[x] a") == 1

    def test_a_failing_size_flush_on_receive_keeps_the_line_and_is_no_decode_error(
        self, tmp_path: Path
    ) -> None:
        fake_sub = _FakeSub(frame_count=1)
        with (
            patch("edumatcher.audit.main.make_subscriber", return_value=fake_sub),
            patch("edumatcher.audit.main.make_replier"),
        ):
            proc = AuditProcess(
                log_path=tmp_path / "audit.log", to_terminal=False, buffer_size=1
            )
        with (
            patch(
                "edumatcher.audit.main.decode",
                return_value=("trade.executed", {"symbol": "AAPL"}),
            ),
            patch.object(proc._file, "write", side_effect=OSError(errno.EIO, "io")),
            # The loop counts it as a write error (test above).
            pytest.raises(OSError),
        ):
            proc._receive_one_message()
        assert proc._records == 1  # accepted, still buffered
        assert len(proc._buffer) == 1
        assert _metric(proc, "audit.decode_errors") == 0
        proc._file.close()

    def test_a_flush_whose_second_day_fails_writes_the_first_day_once(
        self, tmp_path: Path
    ) -> None:
        proc = _quiet_process(tmp_path, buffer_size=1000)
        proc._add_to_buffer("2026-10-24", "[x] day1")
        proc._add_to_buffer("2026-10-25", "[x] day2")
        real = proc._file.write
        calls = {"n": 0}

        def second_fails(day: str, lines: list[str]) -> None:
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError(errno.ENOSPC, "full")
            real(day, lines)

        with patch.object(proc._file, "write", side_effect=second_fails):
            with pytest.raises(OSError):
                proc._flush_buffer()
            proc._flush_buffer()
        proc._file.close()
        text = _all_text(tmp_path)
        assert text.count("[x] day1") == 1 and text.count("[x] day2") == 1

    def test_eintr_does_not_end_the_loop(self, tmp_path: Path) -> None:
        proc = _quiet_process(tmp_path)
        polls = {"n": 0}

        class _Poller:
            def register(self, _sock: Any, _mask: int) -> None:
                return None

            def poll(self, timeout: int) -> dict[Any, int]:
                _ = timeout
                polls["n"] += 1
                if polls["n"] == 1:
                    raise zmq.ZMQError(errno.EINTR)
                proc._running = False
                return {}

        with patch("edumatcher.audit.main.zmq.Poller", return_value=_Poller()):
            proc._eod_seen = True
            proc._receive()
        assert polls["n"] == 2
        proc._file.close()


class TestDeadLoop:
    def test_a_receive_loop_that_dies_ends_run_with_a_failure(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        import time

        proc = _quiet_process(tmp_path)

        def dies() -> None:
            raise zmq.ZMQError(errno.ENOTSOCK)

        proc._receive = dies
        started = time.monotonic()
        with caplog.at_level(logging.CRITICAL):
            assert proc.run() == 1
        assert time.monotonic() - started < 3
        assert "receive loop died" in caplog.text

    def test_a_stopped_run_succeeds(self, tmp_path: Path) -> None:
        proc = _quiet_process(tmp_path)
        proc._running = False
        with patch.object(proc, "_receive"):
            assert proc.run() == 0

    def test_main_exits_1_when_run_fails(self) -> None:
        with (
            patch("sys.argv", ["pm-audit"]),
            patch("edumatcher.audit.main._configure_logging", return_value=30),
            patch("edumatcher.audit.main.session_timezone"),
            patch("edumatcher.audit.main.AuditProcess") as cls,
            patch(
                "edumatcher.audit.main.HealthReporter.start_from_compiled_config",
                return_value=None,
            ),
        ):
            cls.return_value.run.return_value = 1
            with pytest.raises(SystemExit) as exc:
                main()
        assert exc.value.code == 1


class TestIntervalFlush:
    def test_a_line_is_flushed_by_the_loop_within_the_interval_without_a_timer(
        self, tmp_path: Path
    ) -> None:
        import threading
        import time

        proc = _quiet_process(tmp_path, flush_interval=0.2)
        log_path = tmp_path / "audit.log"

        class _Idle:
            def register(self, _sock: Any, _mask: int) -> None:
                return None

            def poll(self, timeout: int) -> dict[Any, int]:
                time.sleep(min(timeout, 50) / 1000)
                return {}

        with (
            patch("edumatcher.audit.main.zmq.Poller", return_value=_Idle()),
            patch("threading.Timer", side_effect=AssertionError("no timer")),
        ):
            proc._add_to_buffer("2026-10-24", "[x] a")
            proc._eod_seen = True
            t = threading.Thread(target=proc._receive)
            t.start()
            deadline = time.monotonic() + 0.5
            while time.monotonic() < deadline and "[x] a" not in log_path.read_text():
                time.sleep(0.02)
            proc._running = False
            t.join(timeout=5)
        assert "[x] a" in log_path.read_text()
        proc._file.close()

    def test_a_young_buffer_waits_for_the_interval(self, tmp_path: Path) -> None:
        proc = _quiet_process(tmp_path, flush_interval=60.0)
        proc._add_to_buffer("2026-10-24", "[x] a")
        proc._flush_if_due()
        assert len(proc._buffer) == 1
        proc._file.close()
