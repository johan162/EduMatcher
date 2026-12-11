"""WP-HPL02: the periodic checkpoint is serialised and written off the loop.

The engine loop takes the snapshot; a CheckpointWriter thread writes it. On a
busy disk the in-loop write took up to 632 ms every 5 s (wp15 soak).

WP-HPL04: the writer serialises in slices with a pause between them, because
one ``json.dumps`` holds the GIL for the whole call and the loop's
dispatches waited behind it for up to ~110 ms (wp17 soak).

WP-HPL05: newest wins per file, so a halt change's book_stats alone does not
drop a full checkpoint still pending.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from edumatcher.engine import persistence
from edumatcher.engine.persistence import (
    SLICE_ENTRIES,
    CheckpointWriter,
    gtc_combos_payload,
    gtc_orders_payload,
    load_gtc_orders,
)
from edumatcher.models.combo import ComboLeg, ComboOrder, ComboType
from edumatcher.models.order import OrderType, Side, TIF
from tests.test_engine_durability import _engine_without_sockets, _order


@pytest.fixture
def writer() -> Iterator[CheckpointWriter]:
    w = CheckpointWriter()
    yield w
    w.close()


class _Gate:
    """Holds every write until released, recording what was written."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()
        self.written: list[Any] = []
        real = persistence.write_json

        def write(path: Path, payload: Any, **kw: Any) -> None:
            self.entered.set()
            assert self.release.wait(5), "the test never released the write"
            real(path, payload, **kw)
            self.written.append(payload)

        monkeypatch.setattr(persistence, "write_json", write)


def _read(path: Path) -> Any:
    return json.loads(path.read_text())


def _no_writer_thread() -> bool:
    return not any(t.name == "engine-checkpoint" for t in threading.enumerate())


class TestCheckpointWriter:
    def test_the_files_are_written_in_order_and_drain_waits(
        self, tmp_path: Path, writer: CheckpointWriter
    ) -> None:
        writer.submit([(tmp_path / "a.json", [1]), (tmp_path / "b.json", {"x": 2})])
        writer.drain()
        assert _read(tmp_path / "a.json") == [1]
        assert _read(tmp_path / "b.json") == {"x": 2}
        assert writer.write_ms > 0

    def test_only_the_newest_pending_checkpoint_is_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A slow disk never makes a queue: the second checkpoint is
        replaced by the third while the first is being written."""
        gate = _Gate(monkeypatch)
        w = CheckpointWriter()
        try:
            path = tmp_path / "book.json"
            w.submit([(path, 1)])
            assert gate.entered.wait(5)
            w.submit([(path, 2)])
            w.submit([(path, 3)])
            gate.release.set()
            w.drain()
        finally:
            gate.release.set()
            w.close()
        assert gate.written == [1, 3]
        assert _read(path) == 3

    def test_a_partial_checkpoint_keeps_the_other_pending_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """WP-HPL05: a halt change sends book_stats alone; the orders of a
        full checkpoint still pending must not be dropped for it."""
        gate = _Gate(monkeypatch)
        w = CheckpointWriter()
        orders, stats = tmp_path / "orders.json", tmp_path / "stats.json"
        try:
            w.submit([(stats, "first")])
            assert gate.entered.wait(5)
            w.submit([(orders, "full"), (stats, "full")])
            w.submit([(stats, "halt")])
            gate.release.set()
            w.drain()
        finally:
            gate.release.set()
            w.close()
        assert gate.written == ["first", "full", "halt"]
        assert _read(orders) == "full"
        assert _read(stats) == "halt"

    def test_a_failed_write_is_counted_and_the_next_one_goes_on(
        self,
        tmp_path: Path,
        writer: CheckpointWriter,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.ERROR, logger="edumatcher.engine.persistence")
        not_a_dir = tmp_path / "file"
        not_a_dir.write_text("")
        writer.submit([(not_a_dir / "book.json", 1)])
        writer.drain()
        assert writer.errors == 1
        assert any(m.startswith("Checkpoint failed:") for m in caplog.messages)
        writer.submit([(tmp_path / "book.json", 2)])
        writer.drain()
        assert _read(tmp_path / "book.json") == 2
        assert writer.errors == 1

    def test_close_writes_what_is_pending_then_stops(self, tmp_path: Path) -> None:
        w = CheckpointWriter()
        w.submit([(tmp_path / "book.json", "last")])
        w.close()
        assert _read(tmp_path / "book.json") == "last"
        assert _no_writer_thread()
        with pytest.raises(RuntimeError):
            w.submit([(tmp_path / "book.json", "late")])


def _orders(n: int) -> list[dict[str, Any]]:
    return [
        {
            "id": f"{i:032d}",
            "client_tag": 'line\nbreak "quoted" ünï',
            "price": 100.25,
            "legs": [{"qty": i, "tags": []}, {}],
            "peak_qty": None,
        }
        for i in range(n)
    ]


class TestSlicedSerialisation:
    """The writer's text is exactly what ``json.dumps(indent=2)`` writes."""

    @pytest.mark.parametrize(
        "payload",
        [
            _orders(2 * SLICE_ENTRIES + 7),
            _orders(SLICE_ENTRIES),
            _orders(1),
            {f"SYM{i}": {"prev_close": i, "cb_window": {"trades": [[i, i]]}} for i in range(SLICE_ENTRIES + 3)},
            {"AAPL": {}},
            [],
            {},
            [[], {}],
        ],
        ids=["list-3-slices", "list-1-slice", "list-1", "dict-2-slices", "dict-1", "empty-list", "empty-dict", "nested-empties"],
    )  # fmt: skip
    def test_the_text_is_the_one_shot_text(self, payload: Any) -> None:
        assert "".join(persistence.json_slices(payload, lambda: None)) == json.dumps(
            payload, indent=2
        )

    def test_it_pauses_between_slices_only(self) -> None:
        pauses: list[None] = []
        pieces = persistence.json_slices(
            _orders(2 * SLICE_ENTRIES + 1), lambda: pauses.append(None)
        )
        assert pauses == []  # nothing is done before the file asks for it
        list(pieces)
        assert len(pauses) == 2  # three slices
        pauses.clear()
        list(
            persistence.json_slices(_orders(SLICE_ENTRIES), lambda: pauses.append(None))
        )
        assert pauses == []

    def test_a_synchronous_save_does_not_pause(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Shutdown, the end-of-day archive and the audit re-run write in
        one go."""
        monkeypatch.setattr(persistence, "json_slices", _never)
        persistence.write_json(tmp_path / "a.json", _orders(3 * SLICE_ENTRIES))
        assert _read(tmp_path / "a.json") == _orders(3 * SLICE_ENTRIES)

    def test_the_writer_pauses_between_slices(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        slept: list[float] = []
        real_sleep = time.sleep

        def sleep(sec: float) -> None:
            if threading.current_thread().name == "engine-checkpoint":
                slept.append(sec)
            real_sleep(sec)

        monkeypatch.setattr(time, "sleep", sleep)
        w = CheckpointWriter()
        try:
            w.submit([(tmp_path / "gtc.json", _orders(3 * SLICE_ENTRIES))])
            w.drain()
        finally:
            w.close()
        assert slept == [persistence.SLICE_PAUSE_SEC] * 2
        assert _read(tmp_path / "gtc.json") == _orders(3 * SLICE_ENTRIES)


def _never(*_: Any) -> str:
    raise AssertionError("a synchronous save must not slice")


class TestThePayloadsShareNothing:
    """The writer serialises on its own thread while the loop goes on."""

    def test_a_combo_payload_does_not_follow_the_live_combo(self) -> None:
        combo = ComboOrder.create(
            combo_id="CMB-1",
            gateway_id="GW01",
            combo_type=ComboType.AON,
            tif=TIF.GTC,
            legs=[
                ComboLeg(
                    symbol="AAPL",
                    side=Side.BUY,
                    order_type=OrderType.LIMIT,
                    quantity=10,
                    tick_decimals=2,
                    price_ticks=10000,
                )
            ],
        )
        combo.child_order_ids = ["child-1"]
        [payload] = gtc_combos_payload([combo])
        combo.child_order_ids.append("child-2")
        combo.leg_fill_qty[0] = 5
        assert payload["child_order_ids"] == ["child-1"]
        assert payload["leg_fill_qty"] == {}

    def test_an_order_payload_does_not_follow_the_live_order(self) -> None:
        order = _order("GTC-1", TIF.GTC)
        [payload] = gtc_orders_payload([order])
        order.remaining_qty = 1
        assert payload["remaining_qty"] == 100


class TestTheEngineCheckpoint:
    def test_the_loop_takes_the_snapshot_and_does_not_wait_for_the_disk(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine = _engine_without_sockets(tmp_path)
        engine._book("AAPL").process(_order("GTC-1", TIF.GTC), match=False)
        gate = _Gate(monkeypatch)
        engine._checkpoints = CheckpointWriter()
        gtc_file = tmp_path / "gtc.json"
        try:
            with (
                patch("edumatcher.engine.main.GTC_ORDERS_FILE", gtc_file),
                patch(
                    "edumatcher.engine.main.GTC_COMBOS_FILE", tmp_path / "combos.json"
                ),
                patch(
                    "edumatcher.engine.main.BOOK_STATS_FILE", tmp_path / "stats.json"
                ),
            ):
                engine._flush_persistence(force=True)  # returns with the disk held
            assert gate.entered.wait(5)
            assert not gtc_file.exists()
            gate.release.set()
            engine._checkpoints.drain()
        finally:
            gate.release.set()
            engine._checkpoints.close()
        assert [o.id for o in load_gtc_orders(gtc_file)] == ["GTC-1"]
        assert _read(tmp_path / "combos.json") == []
        assert "AAPL" in _read(tmp_path / "stats.json")

    def test_without_a_running_loop_the_checkpoint_is_written_in_place(
        self, tmp_path: Path
    ) -> None:
        """Tests and the audit re-run read the files straight after."""
        engine = _engine_without_sockets(tmp_path)
        engine._book("AAPL").process(_order("DAY-1", TIF.DAY), match=False)
        gtc_file = tmp_path / "gtc.json"
        with (
            patch("edumatcher.engine.main.GTC_ORDERS_FILE", gtc_file),
            patch("edumatcher.engine.main.GTC_COMBOS_FILE", tmp_path / "combos.json"),
            patch("edumatcher.engine.main.BOOK_STATS_FILE", tmp_path / "stats.json"),
        ):
            engine._flush_persistence(force=True)
        assert [o.id for o in load_gtc_orders(gtc_file)] == ["DAY-1"]
        assert _no_writer_thread()
