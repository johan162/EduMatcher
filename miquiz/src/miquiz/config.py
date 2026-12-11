"""Server configuration (design §12.1).

All state lives in one data directory, resolved as ``--data-dir`` (CLI), then
``MIQUIZ_DATA_DIR`` (environment), then ``./miquiz-data``. Every file path is
derived from it and is not configured separately.

The server settings come from four layers, highest first:

1. command-line flags of ``miquiz-srv``;
2. ``MIQUIZ_*`` environment variables (an empty value counts as unset, so a
   compose file can leave one blank);
3. ``<data-dir>/miquiz.toml``;
4. built-in defaults.

Settings that admins change at run time live in the database instead (§11).
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = "miquiz-data"
DEFAULT_BIND = "0.0.0.0"
DEFAULT_PORT = 8700
DEFAULT_COOKIE_SECURE = False
# Trust X-Forwarded-* only from a proxy on the same host unless configured.
DEFAULT_FORWARDED_ALLOW_IPS = "127.0.0.1"

TOML_NAME = "miquiz.toml"
DATA_DIR_ENV = "MIQUIZ_DATA_DIR"

_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off"})


class ConfigError(Exception):
    """The configuration is invalid; the message says where and why."""


@dataclass(frozen=True)
class Config:
    data_dir: Path
    bind: str = DEFAULT_BIND
    port: int = DEFAULT_PORT
    cookie_secure: bool = DEFAULT_COOKIE_SECURE
    forwarded_allow_ips: str = DEFAULT_FORWARDED_ALLOW_IPS

    @property
    def toml_path(self) -> Path:
        return self.data_dir / TOML_NAME

    @property
    def db_path(self) -> Path:
        return self.data_dir / "miquiz.db"

    @property
    def secret_key_path(self) -> Path:
        return self.data_dir / "secret.key"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def imports_dir(self) -> Path:
        return self.data_dir / "imports"


def _absolute(raw: str) -> Path:
    return Path(raw).expanduser().absolute()


def resolve_data_dir(cli_value: str | None, env: Mapping[str, str]) -> Path:
    """Return the data directory as an absolute path (it need not exist yet)."""
    if cli_value:
        return _absolute(cli_value)
    if env.get(DATA_DIR_ENV):
        return _absolute(env[DATA_DIR_ENV])
    return _absolute(DEFAULT_DATA_DIR)


# --- value checks shared by every layer ---------------------------------------


def _check_bind(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where}: bind must be a non-empty string")
    return value.strip()


def _check_port(value: object, where: str) -> int:
    # bool is an int subclass; `port = true` must not mean port 1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{where}: port must be an integer")
    if not 1 <= value <= 65535:
        raise ConfigError(f"{where}: port must be between 1 and 65535, got {value}")
    return value


def _check_bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{where}: cookie_secure must be true or false")
    return value


def _check_ips(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where}: forwarded_allow_ips must be a non-empty string")
    return value.strip()


_CHECKS: dict[str, Callable[[object, str], Any]] = {
    "bind": _check_bind,
    "port": _check_port,
    "cookie_secure": _check_bool,
    "forwarded_allow_ips": _check_ips,
}


# --- layers -------------------------------------------------------------------


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read: {exc.strerror or exc}") from exc
    unknown = sorted(set(data) - set(_CHECKS))
    if unknown:
        raise ConfigError(
            f"{path}: unknown setting(s): {', '.join(unknown)} "
            f"(allowed: {', '.join(_CHECKS)})"
        )
    return {key: _CHECKS[key](value, str(path)) for key, value in data.items()}


def _parse_env_port(raw: str) -> int:
    try:
        value = int(raw, 10)
    except ValueError:
        raise ConfigError(f"MIQUIZ_PORT: not an integer: {raw!r}") from None
    return _check_port(value, "MIQUIZ_PORT")


def _parse_env_bool(raw: str) -> bool:
    lowered = raw.strip().lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    raise ConfigError(
        f"MIQUIZ_COOKIE_SECURE: expected true/false, 1/0, yes/no or on/off, got {raw!r}"
    )


_ENV: dict[str, tuple[str, Callable[[str], Any]]] = {
    "bind": ("MIQUIZ_BIND", lambda raw: _check_bind(raw, "MIQUIZ_BIND")),
    "port": ("MIQUIZ_PORT", _parse_env_port),
    "cookie_secure": ("MIQUIZ_COOKIE_SECURE", _parse_env_bool),
    "forwarded_allow_ips": (
        "MIQUIZ_FORWARDED_ALLOW_IPS",
        lambda raw: _check_ips(raw, "MIQUIZ_FORWARDED_ALLOW_IPS"),
    ),
}


def _read_env(env: Mapping[str, str]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for key, (name, parse) in _ENV.items():
        raw = env.get(name, "")
        if raw:
            values[key] = parse(raw)
    return values


_CLI_FLAGS = {
    "bind": "--bind",
    "port": "--port",
    "cookie_secure": "--cookie-secure",
    "forwarded_allow_ips": "--forwarded-allow-ips",
}


def load_config(
    *,
    data_dir: str | None = None,
    bind: str | None = None,
    port: int | None = None,
    cookie_secure: bool | None = None,
    forwarded_allow_ips: str | None = None,
    env: Mapping[str, str] | None = None,
) -> Config:
    """Build the config from CLI values (None = not given), env, TOML, defaults.

    ``env`` defaults to ``os.environ``; tests pass their own mapping.
    """
    environ = os.environ if env is None else env
    directory = resolve_data_dir(data_dir, environ)

    values: dict[str, Any] = _read_toml(directory / TOML_NAME)
    values.update(_read_env(environ))
    cli = {
        "bind": bind,
        "port": port,
        "cookie_secure": cookie_secure,
        "forwarded_allow_ips": forwarded_allow_ips,
    }
    for key, value in cli.items():
        if value is not None:
            values[key] = _CHECKS[key](value, _CLI_FLAGS[key])
    return Config(data_dir=directory, **values)
