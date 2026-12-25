"""
The compiled configuration artifact.

`engine_config.yaml` is what you author. This module defines what the exchange
actually *runs*: a single JSON document at
``<DATA_DIR>/ref_data/engine_config.json`` in which every default is already
resolved and every value already validated.

Why compile at all
------------------
Eight modules used to parse the same YAML independently — the engine plus one
loader per subsystem — each with its own copy of the defaults for its section.
Nothing kept those copies in step, so a default could be changed in one and
silently disagree with the others. Resolving them once, at compile time, leaves
exactly one place where a default is decided and turns every runtime loader
into plain deserialisation.

The codec below is generic rather than hand-written per class: there are around
twenty dataclasses across the eight sections, and hand-rolled ``from_dict``
methods for each would be both more code and one more thing to drift.
"""

from __future__ import annotations

import enum
import functools
import hashlib
import json
import logging
import os
import sys
import types
from dataclasses import dataclass, fields, is_dataclass
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import (
    Any,
    ParamSpec,
    TypeVar,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from edumatcher.alf_gwy.config import AlfGatewayConfig
from edumatcher.config import COMPILED_CONFIG_FILE
from edumatcher.config_include import ConfigIncludeError, load_config_mapping
from edumatcher.api_gateway.config import ApiGatewayConfig
from edumatcher.balf_gwy.config import BalfGatewayConfig
from edumatcher.dc_gateway.config import DcGatewayConfig
from edumatcher.engine.config_loader import EngineConfig
from edumatcher.log_srv.config import LogClientConfig, LogServerConfig
from edumatcher.md_gateway.config import MarketDataGatewayConfig
from edumatcher.monitor.config import MonitorConfig
from edumatcher.ralf_gateway.config import RalfGatewayConfig

log = logging.getLogger(__name__)

# Bumped whenever the artifact's shape changes in a way an older reader would
# misinterpret. A process that meets an unknown version refuses to start rather
# than guessing — see `load_compiled_config`.
#
# 4: prices moved. ComboLeg gained tick_decimals and renamed price/stop_price
# to price_ticks/stop_price_ticks; MMQuoteSeed's bid_price/ask_price became
# bid_price_ticks/ask_price_ticks. A version-3 artifact decoded by this build
# raises a bare TypeError from the codec instead of the refusal above, which
# is the whole reason this constant exists.
#
# 5: added monitor. CompiledConfig gained the `monitor` section (health
# beacons and pm-monitor, docs-design/EduMatcher-Operator-Dashboard.md §14).
# A version-4 artifact has no such key and would fail the codec with a bare
# TypeError on the missing field; the version check refuses it first, with the
# "redeploy with pm-config-deploy" message.
SCHEMA_VERSION = 5

T = TypeVar("T")
P = ParamSpec("P")


class ArtifactError(Exception):
    """The artifact is absent, unreadable, or of an unusable schema version."""


class StaleArtifactError(ArtifactError):
    """The artifact is what a compiler wrote, but another release's.

    ``pm-setup`` recompiles it from the installed YAML.
    """


@dataclass(frozen=True)
class ArtifactMeta:
    """Provenance for one compiled artifact.

    ``source_path`` and ``source_sha256`` describe the YAML this was built
    from. They exist so a process can notice that the authored file has moved
    on since the last compile — the one failure the compile step introduces
    that the previous arrangement did not have.
    """

    schema_version: int
    compiler_version: str
    compiled_at: str
    source_path: str
    source_sha256: str
    #: SHA-256 over every section *except* this meta block, so the artifact
    #: carries a digest of its own payload. Recomputed and checked on every
    #: load, which is what distinguishes a compiled artifact from a file that
    #: merely looks like one: a hand-edit after deployment no longer passes
    #: silently.
    #:
    #: This detects modification, not malice. The digest travels inside the
    #: file it protects, so anyone who edits the payload can recompute it —
    #: proving provenance rather than integrity would need a signature over a
    #: key the artifact does not carry.
    content_sha256: str = ""


@dataclass(frozen=True)
class CompiledConfig:
    """Everything every EduMatcher process needs, already resolved.

    One field per consumer. A section is present even when its subsystem is
    disabled, because "disabled" is itself a resolved value and a reader should
    never have to distinguish absent-from-the-artifact from off.
    """

    meta: ArtifactMeta
    engine: EngineConfig
    alf_gateway: AlfGatewayConfig
    balf_gateway: BalfGatewayConfig
    market_data_gateway: MarketDataGatewayConfig
    post_trade_gateway: RalfGatewayConfig
    dc_gateway: DcGatewayConfig
    log_server: LogServerConfig
    log_client: LogClientConfig
    monitor: MonitorConfig
    api_gateways: dict[str, ApiGatewayConfig]


# ---------------------------------------------------------------------------
# Generic dataclass <-> JSON codec
# ---------------------------------------------------------------------------


def to_jsonable(value: Any) -> Any:
    """Convert a dataclass tree into JSON-safe primitives.

    Enum members are written as their ``value``. Every enum in the config tree
    subclasses ``str``, so this also keeps the artifact readable by eye — a
    reviewer should be able to diff two compiles without a decoder.
    """
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, Path):
        # Written as text, and absolute: the artifact is read by processes
        # started from arbitrary working directories, so a relative path here
        # would resolve differently per process.
        return str(value)
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value


def _is_optional(tp: Any) -> bool:
    return get_origin(tp) in (Union, types.UnionType) and type(None) in get_args(tp)


def _unwrap_optional(tp: Any) -> Any:
    """Return the single non-None member of an optional annotation."""
    remaining = [a for a in get_args(tp) if a is not type(None)]
    return remaining[0] if len(remaining) == 1 else Any


@functools.cache
def _type_hints(tp: type) -> dict[str, Any]:
    """``get_type_hints`` per class, once: it was three quarters of a decode
    (3 172 calls for the soak's artifact, Config Loading review 2026-12, P1)."""
    return get_type_hints(tp)


def from_jsonable(tp: Any, value: Any) -> Any:
    """Rebuild a typed value of annotation *tp* from decoded JSON.

    Deliberately strict about ``None``: an optional field decodes to ``None``
    and nothing else. Absent and zero are different facts throughout this
    codebase, and a codec that quietly substituted one for the other would
    undo that everywhere at once.
    """
    if tp is Any:
        return value
    if isinstance(tp, str):
        # An annotation written as `list["Thing"]` rather than `list[Thing]`.
        # `get_type_hints` resolves the outer string but leaves the argument a
        # plain `str`, and this decoder would then hand back the raw dict —
        # producing a config whose nested values look right in JSON and are
        # the wrong type in Python. Refuse instead of degrading quietly.
        raise ArtifactError(
            f"annotation {tp!r} could not be resolved to a type. Remove the "
            f"quotes around it: `from __future__ import annotations` already "
            f"makes the whole annotation lazy."
        )
    if _is_optional(tp):
        return None if value is None else from_jsonable(_unwrap_optional(tp), value)
    if value is None:
        return None

    origin = get_origin(tp)
    if origin is list:
        args = get_args(tp)
        item_tp = args[0] if args else Any
        return [from_jsonable(item_tp, v) for v in value]
    if origin is tuple:
        # JSON has no tuple, so `to_jsonable` wrote a list. Rebuilding the
        # tuple matters for equality: a config whose `allowed_roles` came back
        # as a list would compare unequal to the one that was compiled.
        args = get_args(tp)
        if not args:
            return tuple(value)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(from_jsonable(args[0], v) for v in value)
        return tuple(from_jsonable(arg, v) for arg, v in zip(args, value))
    if origin is dict:
        key_tp, val_tp = get_args(tp) or (Any, Any)
        return {
            from_jsonable(key_tp, k): from_jsonable(val_tp, v) for k, v in value.items()
        }
    if tp is Path:
        return Path(value)
    if isinstance(tp, type) and issubclass(tp, enum.Enum):
        return tp(value)
    if is_dataclass(tp) and isinstance(tp, type):
        hints = _type_hints(tp)
        kwargs = {
            f.name: from_jsonable(hints[f.name], value[f.name])
            for f in fields(tp)
            if f.name in value
        }
        return tp(**kwargs)
    return value


# ---------------------------------------------------------------------------
# Artifact text
# ---------------------------------------------------------------------------


def load_compiled_config(path: Path | None = None) -> CompiledConfig | None:
    """Read the deployed artifact, or ``None`` when none has been deployed.

    Absence and corruption are treated differently, deliberately.

    *Absence* is a legitimate state — a fresh data directory before the first
    ``pm-config-deploy`` — and returning ``None`` lets each caller fall back to
    the same defaults it used to fall back to when the YAML was missing. That
    matters because roughly twenty processes read the logging sections alone,
    including read-only tools like ``pm-calf-spy`` and ``pm-viewer`` that have
    no business demanding a configured exchange.

    *Corruption*, or an artifact this build cannot read, raises. A deployed
    file that cannot be parsed is not a fresh install; quietly substituting
    defaults there is how a process ends up running settings nobody chose.
    """
    loaded = load_compiled_text(path)
    return None if loaded is None else loaded[0]


#: The last decode of each artifact path, keyed by the file's identity
#: ``(st_dev, st_ino, st_mtime_ns, st_size)``. A process reads the artifact
#: from several modules at start (pm-engine five times, 260 ms each at the
#: soak's size, Config Loading review 2026-12, P1); pm-config-deploy installs
#: by rename, so a redeploy is a new inode and is decoded again. The cached
#: configuration is frozen and no reader mutates its nested collections.
_decoded: dict[Path, tuple[tuple[int, int, int, int], tuple[CompiledConfig, str]]] = {}


def load_compiled_text(path: Path | None = None) -> tuple[CompiledConfig, str] | None:
    """``load_compiled_config``, with the artifact's text from the same read:
    the engine announces exactly the bytes it runs on (``system.startup``)."""
    target = COMPILED_CONFIG_FILE if path is None else path
    if not target.exists():
        return None
    try:
        with target.open("rb") as handle:
            st = os.fstat(handle.fileno())
            key = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
            cached = _decoded.get(target)
            if cached is not None and cached[0] == key:
                return cached[1]
            text = handle.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ArtifactError(
            f"{target}: cannot read the compiled config: {exc}"
        ) from exc
    try:
        loaded = decode(text), text
        _decoded[target] = (key, loaded)
        return loaded
    except ArtifactError as exc:
        # decode() is given text, so it cannot name the file. Where the
        # artifact lives is exactly what the reader does not know -- it is
        # derived from DATA_DIR, never passed in -- and without it a stale
        # deployment sends people hunting for a file they cannot find.
        raise ArtifactError(f"{target}: {exc}") from exc


def staleness(config: CompiledConfig) -> str | None:
    """Return a warning when the authored source has changed since compiling.

    Compiling introduces exactly one failure mode the previous arrangement did
    not have: editing the YAML and forgetting to deploy, so the exchange keeps
    running the previous configuration while the file on disk says otherwise.
    This is the check for it.

    The comparison is against ``meta.source_path`` — the file the operator
    edits — not against the copy deploy leaves beside the artifact, which is
    by construction the exact bytes that were compiled and could never differ.

    Returns ``None`` when the source is unreachable. A configuration compiled
    on another machine, or from a file since moved, is not evidence of
    staleness, and warning about it would train people to ignore the warning.
    """
    source = Path(config.meta.source_path)
    try:
        if not source.is_file():
            return None
        current = config_digest(load_config_mapping(source).files)
    except OSError:
        return None
    except ConfigIncludeError as exc:
        return (
            f"{source} has changed since the running configuration was compiled "
            f"at {config.meta.compiled_at} and no longer loads ({exc}) — this "
            f"exchange is still running the previous one."
        )

    if current == config.meta.source_sha256:
        return None
    return (
        f"{source} has changed since the running configuration was compiled "
        f"at {config.meta.compiled_at} — this exchange is still running the "
        f"previous one. Run pm-config-deploy to pick up the edit."
    )


def report_deployment() -> None:
    """Log which configuration a starting process is about to run.

    Called by every process that reads the exchange configuration, so that
    "which config is this running?" is answerable from the log alone — the
    question that took an afternoon to answer when each process resolved its
    own path. Logs through this module's own logger, not the caller's, so
    each message has one log-ledger key whichever process emits it (the
    row's ``process`` column still says which).
    """
    try:
        config = load_compiled_config()
    except ArtifactError as exc:
        log.critical(
            "cannot read the deployed configuration: %s. Check the source config "
            "and run pm-config-deploy to regenerate the artifact.",
            exc,
        )
        raise

    if config is None:
        log.warning(
            "no compiled configuration at %s — running on built-in defaults. "
            "Run pm-config-deploy to install one.",
            COMPILED_CONFIG_FILE,
        )
        return

    log.info(
        "using compiled config %s (compiled %s from %s)",
        COMPILED_CONFIG_FILE,
        config.meta.compiled_at,
        config.meta.source_path,
    )
    warning = staleness(config)
    if warning:
        log.warning("the running configuration is out of date: %s", warning)


def exit_on_config_error(main: Callable[P, T]) -> Callable[P, T]:
    """Turn an unusable deployed configuration into a clean exit 1.

    For console-script entry points. An artifact that is damaged or compiled
    by another build is a foreseeable operator state, not a bug, so it gets
    one line on stderr instead of a traceback. Most processes first read the
    artifact while configuring logging, so the message cannot rely on logging;
    it is also logged when a handler is already in place.
    """

    @functools.wraps(main)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return main(*args, **kwargs)
        except ArtifactError as exc:
            if logging.getLogger().handlers:
                log.critical(
                    "cannot start, the deployed configuration is unusable: %s", exc
                )
            print(
                f"{Path(sys.argv[0]).name}: cannot start, the deployed "
                f"configuration is unusable: {exc}",
                file=sys.stderr,
            )
            raise SystemExit(1) from None

    return wrapper


def source_digest(text: str) -> str:
    """Return the SHA-256 of an authored config's text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def config_digest(files: Sequence[Path]) -> str:
    """Return the SHA-256 of an authored config and the files it includes.

    *files* is ``LoadedConfig.files``: the main file first, then the includes.
    The includes are hashed with their names relative to the main file, so
    renaming or reordering one changes the digest. A config without includes
    digests exactly like ``source_digest`` of its text.
    """
    main, *includes = files
    digest = hashlib.sha256(main.read_bytes())
    for path in includes:
        name = path.relative_to(main.parent).as_posix()
        digest.update(b"\0" + name.encode("utf-8") + b"\0" + path.read_bytes())
    return digest.hexdigest()


def _payload_text(payload: dict[str, Any]) -> str:
    """Deterministic JSON for a decoded artifact body."""
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def content_digest(config: CompiledConfig) -> str:
    """Return the SHA-256 of everything in *config* except its meta block.

    Meta is excluded because the digest lives there; including it would be
    self-referential. Excluding it also means a recompile of an unchanged
    source produces an unchanged digest even though ``compiled_at`` moved on,
    so the digest answers "is this the same configuration?" rather than "was
    this the same compile run?".
    """
    payload = to_jsonable(config)
    payload.pop("meta", None)
    return hashlib.sha256(_payload_text(payload).encode("utf-8")).hexdigest()


def encode(config: CompiledConfig) -> str:
    """Serialise to deterministic JSON text.

    Sorted keys and a fixed indent, so recompiling an unchanged source yields a
    byte-identical file. That makes "did the configuration change?" answerable
    with a checksum, and keeps a redeploy from looking like an edit.
    """
    payload = to_jsonable(config)
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def decode(text: str) -> CompiledConfig:
    """Parse artifact text, rejecting a schema version this build cannot read."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ArtifactError(f"compiled config is not valid JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise ArtifactError("compiled config must be a JSON object")

    meta = payload.get("meta")
    if not isinstance(meta, dict) or "schema_version" not in meta:
        raise ArtifactError("compiled config has no meta.schema_version")

    version = meta["schema_version"]
    if version != SCHEMA_VERSION:
        raise StaleArtifactError(
            f"compiled config has schema version {version}, but this build "
            f"reads version {SCHEMA_VERSION} — redeploy with pm-config-deploy, "
            "or run pm-setup to recompile the installed configuration"
        )

    # A recorded digest that no longer matches has two quite different causes,
    # and reporting both as "modified" sent people hunting for an edit that
    # never happened.
    #
    # Hashing the payload exactly as it sits on disk answers "was this file
    # edited?" before anything is decoded, so an edit is reported as an edit
    # whatever it broke (an enum value no member has, a section of the wrong
    # shape) rather than as the decoder's own error.
    #
    # `content_digest` then hashes the decoded tree re-serialised by *this*
    # build. `from_jsonable` fills a key the file lacks from the field's default
    # and `to_jsonable` writes every declared field back out, so on an intact
    # file that round trip stops being the identity exactly when a
    # configuration dataclass gained or lost a field: the schema moved.
    #
    # pm-config-deploy always records the digest, so an artifact without one
    # was not written by it: blanking the field is how an edit would otherwise
    # switch the check off (Config Loading review 2026-12, C3).
    recorded = meta.get("content_sha256")
    if not recorded:
        raise ArtifactError(
            "compiled config carries no content digest (meta.content_sha256), "
            "so it was not written by pm-config-deploy — run pm-config-deploy "
            "rather than editing the deployed artifact"
        )
    on_disk = hashlib.sha256(
        _payload_text({k: v for k, v in payload.items() if k != "meta"}).encode("utf-8")
    ).hexdigest()
    if on_disk != recorded:
        raise ArtifactError(
            "compiled config has been modified since it was compiled "
            f"(payload digest {on_disk[:12]}… does not match the recorded "
            f"{recorded[:12]}…) — edit the source and run pm-config-deploy "
            "rather than editing the deployed artifact"
        )

    try:
        result = from_jsonable(CompiledConfig, payload)
    except ArtifactError:
        raise
    except Exception as exc:
        # The file is intact, so the payload is what a compiler wrote: a shape
        # this build cannot decode is a schema change.
        raise StaleArtifactError(
            f"compiled config cannot be decoded by this build ({exc}) — run "
            "pm-setup or pm-config-deploy to recompile it"
        ) from exc
    assert isinstance(result, CompiledConfig)

    if content_digest(result) != recorded:
        raise StaleArtifactError(
            "compiled config is intact but was compiled against a "
            "different configuration schema: it was written by version "
            f"{result.meta.compiler_version}, and this build declares a "
            "different set of configuration fields. Nothing has been "
            "edited — run pm-setup or pm-config-deploy to recompile it"
        )
    return result


__all__ = [
    "SCHEMA_VERSION",
    "StaleArtifactError",
    "ArtifactError",
    "ArtifactMeta",
    "CompiledConfig",
    "content_digest",
    "decode",
    "encode",
    "exit_on_config_error",
    "load_compiled_config",
    "report_deployment",
    "staleness",
    "from_jsonable",
    "config_digest",
    "source_digest",
    "to_jsonable",
]
