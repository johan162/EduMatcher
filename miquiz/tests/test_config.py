"""Data directory resolution and config precedence (design §12.1, §14)."""

from __future__ import annotations

from pathlib import Path

import pytest

from miquiz.config import (
    DEFAULT_BIND,
    DEFAULT_FORWARDED_ALLOW_IPS,
    DEFAULT_PORT,
    Config,
    ConfigError,
    load_config,
    resolve_data_dir,
)


def write_toml(data_dir: Path, text: str) -> None:
    (data_dir / "miquiz.toml").write_text(text, encoding="utf-8")


# --- data directory ----------------------------------------------------------


def test_data_dir_defaults_to_miquiz_data_in_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert resolve_data_dir(None, {}) == tmp_path / "miquiz-data"


def test_data_dir_env_beats_default(tmp_path: Path) -> None:
    env = {"MIQUIZ_DATA_DIR": str(tmp_path / "from-env")}
    assert resolve_data_dir(None, env) == tmp_path / "from-env"


def test_data_dir_cli_beats_env(tmp_path: Path) -> None:
    env = {"MIQUIZ_DATA_DIR": str(tmp_path / "from-env")}
    assert resolve_data_dir(str(tmp_path / "from-cli"), env) == tmp_path / "from-cli"


def test_data_dir_is_made_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    resolved = resolve_data_dir("relative/dir", {})
    assert resolved.is_absolute()
    assert resolved == tmp_path / "relative" / "dir"


def test_empty_env_data_dir_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert resolve_data_dir(None, {"MIQUIZ_DATA_DIR": ""}) == tmp_path / "miquiz-data"


# --- defaults and derived paths ----------------------------------------------


def test_defaults_without_toml(data_dir: Path) -> None:
    config = load_config(data_dir=str(data_dir), env={})
    assert config == Config(data_dir=data_dir)
    assert config.bind == DEFAULT_BIND == "0.0.0.0"
    assert config.port == DEFAULT_PORT == 8700
    assert config.cookie_secure is False
    assert config.forwarded_allow_ips == DEFAULT_FORWARDED_ALLOW_IPS


def test_paths_are_derived_from_the_data_dir(data_dir: Path) -> None:
    config = Config(data_dir=data_dir)
    assert config.db_path == data_dir / "miquiz.db"
    assert config.secret_key_path == data_dir / "secret.key"
    assert config.toml_path == data_dir / "miquiz.toml"
    assert config.backups_dir == data_dir / "backups"
    assert config.imports_dir == data_dir / "imports"


def test_data_dir_comes_from_env_when_no_cli(data_dir: Path) -> None:
    config = load_config(env={"MIQUIZ_DATA_DIR": str(data_dir)})
    assert config.data_dir == data_dir


# --- precedence: CLI > env > TOML > default ----------------------------------


def test_toml_beats_default(data_dir: Path) -> None:
    write_toml(
        data_dir,
        'bind = "127.0.0.1"\nport = 9000\ncookie_secure = true\n'
        'forwarded_allow_ips = "10.0.0.5"\n',
    )
    config = load_config(data_dir=str(data_dir), env={})
    assert (config.bind, config.port) == ("127.0.0.1", 9000)
    assert config.cookie_secure is True
    assert config.forwarded_allow_ips == "10.0.0.5"


def test_env_beats_toml(data_dir: Path) -> None:
    write_toml(data_dir, 'bind = "127.0.0.1"\nport = 9000\ncookie_secure = true\n')
    env = {
        "MIQUIZ_BIND": "192.168.1.10",
        "MIQUIZ_PORT": "9100",
        "MIQUIZ_COOKIE_SECURE": "false",
        "MIQUIZ_FORWARDED_ALLOW_IPS": "10.0.0.6",
    }
    config = load_config(data_dir=str(data_dir), env=env)
    assert (config.bind, config.port) == ("192.168.1.10", 9100)
    assert config.cookie_secure is False
    assert config.forwarded_allow_ips == "10.0.0.6"


def test_cli_beats_env(data_dir: Path) -> None:
    env = {
        "MIQUIZ_BIND": "192.168.1.10",
        "MIQUIZ_PORT": "9100",
        "MIQUIZ_COOKIE_SECURE": "false",
        "MIQUIZ_FORWARDED_ALLOW_IPS": "10.0.0.6",
    }
    config = load_config(
        data_dir=str(data_dir),
        bind="10.1.1.1",
        port=9200,
        cookie_secure=True,
        forwarded_allow_ips="10.0.0.7",
        env=env,
    )
    assert (config.bind, config.port) == ("10.1.1.1", 9200)
    assert config.cookie_secure is True
    assert config.forwarded_allow_ips == "10.0.0.7"


def test_precedence_is_per_key(data_dir: Path) -> None:
    write_toml(data_dir, "port = 9000\n")
    config = load_config(data_dir=str(data_dir), env={"MIQUIZ_BIND": "127.0.0.1"})
    assert (config.bind, config.port) == ("127.0.0.1", 9000)


def test_empty_env_value_is_ignored(data_dir: Path) -> None:
    write_toml(data_dir, "port = 9000\n")
    config = load_config(data_dir=str(data_dir), env={"MIQUIZ_PORT": ""})
    assert config.port == 9000


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("true", True),
        ("TRUE", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("false", False),
        ("0", False),
        ("No", False),
        ("off", False),
    ],
)
def test_env_booleans(data_dir: Path, raw: str, expected: bool) -> None:
    config = load_config(data_dir=str(data_dir), env={"MIQUIZ_COOKIE_SECURE": raw})
    assert config.cookie_secure is expected


# --- invalid input -----------------------------------------------------------


@pytest.mark.parametrize("raw", ["abc", "0", "65536", "-1", "80.5"])
def test_invalid_env_port_is_rejected(data_dir: Path, raw: str) -> None:
    with pytest.raises(ConfigError, match="MIQUIZ_PORT"):
        load_config(data_dir=str(data_dir), env={"MIQUIZ_PORT": raw})


def test_invalid_env_bool_is_rejected(data_dir: Path) -> None:
    with pytest.raises(ConfigError, match="MIQUIZ_COOKIE_SECURE"):
        load_config(data_dir=str(data_dir), env={"MIQUIZ_COOKIE_SECURE": "maybe"})


def test_invalid_cli_port_is_rejected(data_dir: Path) -> None:
    with pytest.raises(ConfigError, match="--port"):
        load_config(data_dir=str(data_dir), port=70000, env={})


@pytest.mark.parametrize(
    ("toml", "match"),
    [
        ('port = "8700"\n', "port"),
        ("port = true\n", "port"),
        ("port = 0\n", "port"),
        ('cookie_secure = "yes"\n', "cookie_secure"),
        ("bind = 5\n", "bind"),
        ('bind = ""\n', "bind"),
        ("forwarded_allow_ips = 1\n", "forwarded_allow_ips"),
    ],
)
def test_invalid_toml_values_are_rejected(
    data_dir: Path, toml: str, match: str
) -> None:
    write_toml(data_dir, toml)
    with pytest.raises(ConfigError, match=match):
        load_config(data_dir=str(data_dir), env={})


def test_unknown_toml_key_is_rejected(data_dir: Path) -> None:
    # The data directory itself is never configured in the TOML (design §12.1).
    write_toml(data_dir, 'data_dir = "/elsewhere"\nprot = 1\n')
    with pytest.raises(ConfigError, match="data_dir, prot"):
        load_config(data_dir=str(data_dir), env={})


def test_malformed_toml_names_the_file(data_dir: Path) -> None:
    write_toml(data_dir, "port = = 1\n")
    with pytest.raises(ConfigError, match="miquiz.toml"):
        load_config(data_dir=str(data_dir), env={})


def test_unreadable_toml_is_an_error(data_dir: Path) -> None:
    (data_dir / "miquiz.toml").mkdir()
    with pytest.raises(ConfigError, match="miquiz.toml"):
        load_config(data_dir=str(data_dir), env={})
