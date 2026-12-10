"""WP-HPL02: the periodic checkpoint is serialised and written off the loop.

The engine loop takes the snapshot; a CheckpointWriter thread writes it. On a
busy disk the in-loop write took up to 632 ms every 5 s (wp15 soak).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from edumatcher.engine import persistence
from edumatcher.engine.persistence import (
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

        def write(path: Path, payload: Any) -> None:
            self.entered.set()
            assert self.release.wait(5), "the test never released the write"
            real(path, payload)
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
