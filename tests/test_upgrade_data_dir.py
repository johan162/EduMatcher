"""A data directory of release 1.0.0 works with this build (L057).

``edumatcher.sh upgrade`` keeps the data directory, so every file in it has to
open in the next release with its contents intact. ``data_dir_1_0_0.tar.gz``
was recorded with the released 1.0.0 package by ``tools/record_data_dir.sh``:
one trade (TRADER01 sold 300 AAPL to MM01), one resting GTC order, a close and
an end-of-day settlement.

A failure here means a stored format changed. Raise its version and add a step
that brings a file of the previous minor release up to it (a table, a column
or an index, nothing that rewrites history); do not change the recording.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tarfile
from contextlib import closing
from pathlib import Path

import pytest

from edumatcher.audit.service.jobs import JobStore
from edumatcher.audit.service.review import ReviewStore
from edumatcher.clearing.store import open_writer_connection
from edumatcher.compdb import store as compdb
from edumatcher.config_artifact import SCHEMA_VERSION, StaleArtifactError, decode
from edumatcher.engine.persistence import load_book_stats, load_gtc_orders
from edumatcher.eod.ledger import LedgerError, open_ledger
from edumatcher.log_srv.schema import open_db as open_log_db
from edumatcher.monitor.store import IncompatibleStoreError, MetricsStore
from edumatcher.stats.main import _open_db as open_stats_db

RECORDING = Path(__file__).parent / "fixtures" / "data_dir_1_0_0.tar.gz"
ZONE = "Europe/Stockholm"
ARTIFACT = "ref_data/engine_config.json"


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    with tarfile.open(RECORDING) as tar:
        tar.extractall(tmp_path, filter="data")
    return tmp_path / "data"


def _version(path: Path) -> int:
    with closing(sqlite3.connect(path)) as conn:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _set_version(path: Path, version: int) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.execute(f"PRAGMA user_version = {version}")


def _metrics(path: Path) -> MetricsStore:
    return MetricsStore(path, ZONE, raw_hours=6, minute_days=30)


def _pm_setup(data_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from edumatcher.setup_cmd import main; "
            "sys.argv = ['pm-setup', *sys.argv[1:]]; main()",
            *args,
        ],
        env={**os.environ, "EDUMATCHER_DATA_DIR": str(data_dir)},
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


class TestFilesOfRelease100:
    def test_positions(self, data_dir: Path) -> None:
        with closing(open_writer_connection(data_dir / "clearing.db")) as conn:
            rows = conn.execute(
                "SELECT gateway_id, net_qty FROM gateway_symbol_positions "
                "ORDER BY gateway_id"
            ).fetchall()
        assert [tuple(r) for r in rows] == [("MM01", 300), ("TRADER01", -300)]

    def test_statistics(self, data_dir: Path) -> None:
        with closing(
            open_stats_db(data_dir / "stats.db", session_tz_name=ZONE)
        ) as conn:
            count = conn.execute("SELECT COUNT(*) FROM trade_log").fetchone()[0]
        assert count == 1

    def test_logs(self, data_dir: Path) -> None:
        with closing(open_log_db(data_dir / "log.db")) as conn:
            count = conn.execute("SELECT COUNT(*) FROM log_events").fetchone()[0]
        assert count > 0

    def test_settlement(self, data_dir: Path) -> None:
        with closing(open_ledger(data_dir / "eod.db")) as conn:
            accounts = conn.execute("SELECT COUNT(*) FROM eod_settlement").fetchone()[0]
        assert accounts == 2

    def test_metrics(self, data_dir: Path) -> None:
        store = _metrics(data_dir / "metrics.db")
        try:
            count = store.conn.execute("SELECT COUNT(*) FROM samples_1m").fetchone()[0]
        finally:
            store.close(0.0)
        assert count > 0

    def test_resting_orders(self, data_dir: Path) -> None:
        orders = load_gtc_orders(data_dir / "gtc_orders.json")
        assert [(o.gateway_id, o.symbol, o.remaining_qty) for o in orders] == [
            ("TRADER02", "MSFT", 50)
        ]
        assert "AAPL" in load_book_stats(data_dir / "book_stats.json")[0]

    def test_companies_and_audit_stores(self, data_dir: Path) -> None:
        with closing(compdb.connect(data_dir / "companies.db")) as conn:
            assert conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0] > 0
        # Their schema is applied on open: an incompatible file fails here.
        JobStore(data_dir / "audit-gui" / "jobs.db")
        ReviewStore(data_dir / "audit-gui" / "review.db")


@pytest.mark.parametrize(
    ("name", "open_and_close", "error"),
    [
        (
            "clearing.db",
            lambda p: open_writer_connection(p).close(),
            RuntimeError,
        ),
        ("eod.db", lambda p: open_ledger(p).close(), LedgerError),
        ("metrics.db", lambda p: _metrics(p).close(0.0), IncompatibleStoreError),
    ],
)
class TestVersionNumbers:
    """These three had no version in 1.0.0: a file without one is version 1."""

    def test_an_old_and_a_new_file_get_one(
        self, data_dir: Path, name: str, open_and_close, error
    ) -> None:
        assert _version(data_dir / name) == 0
        open_and_close(data_dir / name)
        assert _version(data_dir / name) == 1
        open_and_close(data_dir / f"new-{name}")
        assert _version(data_dir / f"new-{name}") == 1

    def test_a_file_of_a_later_release_is_refused_untouched(
        self, data_dir: Path, name: str, open_and_close, error
    ) -> None:
        _set_version(data_dir / name, 2)
        with pytest.raises(error, match=rf"{name} has format version 2.*needs 1"):
            open_and_close(data_dir / name)
        assert _version(data_dir / name) == 2


class TestConfiguration:
    def _age(self, data_dir: Path, **meta: object) -> None:
        path = data_dir / ARTIFACT
        payload = json.loads(path.read_text())
        payload["meta"].update(meta)
        path.write_text(json.dumps(payload))

    def test_the_recorded_configuration_loads_after_pm_setup(
        self, data_dir: Path
    ) -> None:
        result = _pm_setup(data_dir)
        assert result.returncode == 0, result.stderr
        config = decode((data_dir / ARTIFACT).read_text())
        assert set(config.engine.symbols) == {"AAPL", "MSFT", "TSLA"}

    def test_pm_setup_recompiles_an_artifact_of_another_version(
        self, data_dir: Path
    ) -> None:
        """From the installed YAML, not from the bundled example."""
        self._age(data_dir, schema_version=SCHEMA_VERSION - 1)
        with pytest.raises(StaleArtifactError, match="run pm-setup"):
            decode((data_dir / ARTIFACT).read_text())

        result = _pm_setup(data_dir, "--config", "s1-basic")

        assert result.returncode == 0, result.stderr
        assert "recompiled" in result.stdout
        config = decode((data_dir / ARTIFACT).read_text())
        assert len(config.engine.symbols) == 3
        assert config.engine.sessions_enabled is True

    def test_pm_setup_keeps_a_current_artifact(self, data_dir: Path) -> None:
        _pm_setup(data_dir)
        before = (data_dir / ARTIFACT).read_bytes()
        assert "kept" in _pm_setup(data_dir).stdout
        assert (data_dir / ARTIFACT).read_bytes() == before

    def test_pm_setup_does_not_replace_an_edited_artifact(self, data_dir: Path) -> None:
        path = data_dir / ARTIFACT
        payload = json.loads(path.read_text())
        payload["engine"]["sessions_enabled"] = False
        path.write_text(json.dumps(payload))
        before = path.read_bytes()
        _pm_setup(data_dir)
        assert path.read_bytes() == before

    def test_pm_setup_says_so_when_the_yaml_does_not_compile(
        self, data_dir: Path
    ) -> None:
        self._age(data_dir, schema_version=SCHEMA_VERSION - 1)
        (data_dir / "ref_data" / "engine_config.yaml").write_text("symbols: 3\n")
        result = _pm_setup(data_dir)
        assert result.returncode == 1
        assert "engine_config.yaml" in result.stderr
