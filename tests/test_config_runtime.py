"""Tests for config.py environment variable resolution."""

from __future__ import annotations

import sys
import types
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock

import pytest

import edumatcher.config
from edumatcher import data_dir


def _reload_config(
    monkeypatch: pytest.MonkeyPatch,
    env: dict[str, str],
    request: pytest.FixtureRequest,
) -> types.ModuleType:
    """Reload edumatcher.config with *env* set and return the module.

    Popping edumatcher.config from sys.modules and re-importing it mutates
    process-global state that outlives monkeypatch's own undo stack (which
    only restores environment variables, not sys.modules). Left alone, the
    rebound module — with whatever tmp_path-derived DATA_DIR it was last
    reloaded with — stays installed in sys.modules for every other test in
    the same worker process, including ones that deleted their tmp_path
    already. Under pytest-xdist that produced an intermittent failure in
    test_stats_and_orders.py depending on test interleaving. Restore the
    original module object in both sys.modules and the parent package on
    teardown so later imports and previously imported functions use the same
    module.
    """
    original = sys.modules["edumatcher.config"]
    original_package_config = edumatcher.config

    def _restore() -> None:
        sys.modules["edumatcher.config"] = original
        edumatcher.config = original_package_config

    request.addfinalizer(_restore)

    for var in ("EDUMATCHER_DATA_DIR", "EDUMATCHER_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    # Remove cached module so it re-evaluates the top-level expressions
    sys.modules.pop("edumatcher.config", None)
    import edumatcher.config as cfg  # noqa: PLC0415

    return cfg


@pytest.mark.parametrize("reload_count", [1, 2])
def test_config_reload_restores_module_identity(
    monkeypatch: pytest.MonkeyPatch,
    reload_count: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original = sys.modules["edumatcher.config"]
    with monkeypatch.context() as patch, ExitStack() as finalizers:
        request = Mock(spec=pytest.FixtureRequest)
        request.addfinalizer.side_effect = finalizers.callback
        for _ in range(reload_count):
            reloaded = _reload_config(
                patch, {"EDUMATCHER_DATA_DIR": str(original.DATA_DIR)}, request
            )
            assert reloaded is not original
            assert edumatcher.config is reloaded
            assert sys.modules["edumatcher.config"] is reloaded

    assert sys.modules["edumatcher.config"] is original
    assert edumatcher.config is original
    import edumatcher.config as cfg

    assert cfg is original
    assert capsys.readouterr().err == ""


class TestDataDirResolution:
    def test_env_var_wins(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        request: pytest.FixtureRequest,
    ) -> None:
        custom_path = tmp_path / "custom_data"
        custom_path.mkdir()
        custom = str(custom_path)
        cfg = _reload_config(monkeypatch, {"EDUMATCHER_DATA_DIR": custom}, request)
        assert cfg.DATA_DIR == Path(custom).resolve()
        # All derived paths share the same root
        assert cfg.GTC_ORDERS_FILE.parent == cfg.DATA_DIR
        assert cfg.STATS_DB_FILE.parent == cfg.DATA_DIR

    def test_a_missing_env_directory_is_not_replaced_by_cwd_data(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        request: pytest.FixtureRequest,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """L049 (WP-REL32): the set directory is the data directory even
        before it exists; a ./data in the current directory does not take
        its place. (Fails today: ./data wins.)"""
        monkeypatch.chdir(tmp_path)
        (tmp_path / "data").mkdir()
        wanted = tmp_path / "new"

        cfg = _reload_config(monkeypatch, {"EDUMATCHER_DATA_DIR": str(wanted)}, request)

        assert cfg.DATA_DIR == wanted
        assert not wanted.exists()
        assert (
            f"EDUMATCHER_DATA_DIR={wanted} does not exist; run pm-setup first"
            in capsys.readouterr().err
        )

    def test_source_tree_default(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        request: pytest.FixtureRequest,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        source_dir = tmp_path / "src"
        source_data = source_dir / "data"
        source_data.mkdir(parents=True)
        monkeypatch.setattr(data_dir, "_src_dir", source_dir)
        cfg = _reload_config(monkeypatch, {}, request)
        assert data_dir._IN_SOURCE_TREE is True
        assert cfg.DATA_DIR == source_data
        assert capsys.readouterr().err == ""

    @pytest.mark.parametrize("fallback_exists", [False, True])
    def test_missing_source_directory_warns(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        request: pytest.FixtureRequest,
        capsys: pytest.CaptureFixture[str],
        fallback_exists: bool,
    ) -> None:
        source_dir = tmp_path / "src"
        monkeypatch.setattr(data_dir, "_src_dir", source_dir)
        monkeypatch.chdir(tmp_path)
        fallback = tmp_path / "data"
        if fallback_exists:
            fallback.mkdir()

        cfg = _reload_config(monkeypatch, {}, request)

        assert cfg.DATA_DIR == (fallback if fallback_exists else source_dir / "data")
        assert not (source_dir / "data").exists()
        warning = capsys.readouterr().err
        assert "WARNING: data directory from source-tree default" in warning
        assert ("using ./data found" in warning) is fallback_exists

    def test_installed_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """An installed (site-packages) package defaults to the XDG location."""
        monkeypatch.delenv("EDUMATCHER_DATA_DIR", raising=False)
        monkeypatch.setattr(data_dir, "_IN_SOURCE_TREE", False)

        assert data_dir.data_dir_preference() == (
            Path("~/.local/share/edumatcher").expanduser(),
            "installed default",
        )


class TestEngineConfigResolution:
    def test_travels_with_the_data_dir(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        request: pytest.FixtureRequest,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # One data directory is one exchange instance: pointing at a different
        # data dir must relocate the config along with stats.db and log.db,
        # never leave it behind pointing at the previous instance's file.
        custom_path = tmp_path / "custom_data"
        custom_path.mkdir()
        custom = str(custom_path)
        cfg = _reload_config(monkeypatch, {"EDUMATCHER_DATA_DIR": custom}, request)

        assert cfg.ENGINE_CONFIG_FILE.parent.parent == cfg.DATA_DIR
        assert cfg.ENGINE_CONFIG_FILE.parent == cfg.REF_DATA_DIR
        assert cfg.DATA_DIR == custom_path
        assert capsys.readouterr().err == ""

    def test_ignores_a_config_override(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        request: pytest.FixtureRequest,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # EDUMATCHER_CONFIG is gone. Honouring it for some processes and not
        # others is the divergence this resolution exists to prevent, so a
        # leftover export in a shell profile must have no effect at all.
        chosen_dir = tmp_path / "d"
        chosen_dir.mkdir()
        data_dir = str(chosen_dir)
        stray = str(tmp_path / "stray.yaml")

        without = _reload_config(
            monkeypatch, {"EDUMATCHER_DATA_DIR": data_dir}, request
        ).ENGINE_CONFIG_FILE
        with_stray = _reload_config(
            monkeypatch,
            {"EDUMATCHER_DATA_DIR": data_dir, "EDUMATCHER_CONFIG": stray},
            request,
        ).ENGINE_CONFIG_FILE

        assert with_stray == without
        assert with_stray != Path(stray)
        assert with_stray.parent == chosen_dir / "ref_data"
        assert capsys.readouterr().err == ""

    def test_two_data_dirs_never_share_a_config(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        request: pytest.FixtureRequest,
    ) -> None:
        # Both candidate dirs must actually exist, or EDUMATCHER_DATA_DIR is
        # correctly ignored in favour of the ./data fallback (tier 4) — see
        # test_env_var_wins — and both reloads would resolve to the same
        # ./data, defeating the point of this test.
        dir_a = tmp_path / "a"
        dir_b = tmp_path / "b"
        dir_a.mkdir()
        dir_b.mkdir()
        first = _reload_config(
            monkeypatch, {"EDUMATCHER_DATA_DIR": str(dir_a)}, request
        ).ENGINE_CONFIG_FILE
        second = _reload_config(
            monkeypatch, {"EDUMATCHER_DATA_DIR": str(dir_b)}, request
        ).ENGINE_CONFIG_FILE

        assert first != second
