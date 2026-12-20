# GENERATED FROM spec/messages/risk.yaml - DO NOT EDIT
#
# Regenerate with:  poetry run pm-msgen generate
"""Generated bindings for the ``risk`` message family.

Family version 1. Every symbol here is derived from ``spec/messages/risk.yaml``; edit
the spec, not this file.

``pm-msgen check`` fails the build if this file and the spec disagree. See
../../../../docs/books/architecture-and-development/part-4-developing/040-message-
generation.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, cast

from edumatcher.models import message as _msg
from edumatcher.models.generated._runtime import (
    MessageValidationError,
    as_ticks as _as_ticks,
)

FAMILY = "risk"
FAMILY_VERSION = 1


TOPIC_KILL_SWITCH = "risk.kill_switch"
_TOPIC_KILL_SWITCH_BYTES = "risk.kill_switch".encode()


_KILL_SWITCH_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": 'Scope to one instrument; "" cancels across all of them.',
        "constraints": {"max_len": 16},
    },
    {
        "name": "note",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "Free-text reason, recorded on the admin monitor.",
        "constraints": {"max_len": 256},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "Echoed on the ack. A kill-switch ack carries no natural identifier - unlike the symbol acks, which carry `symbol` - so without this two concurrent mass cancels for one gateway are indistinguishable once both acks are in flight.",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class KillSwitch:
    """Gateway or admin to engine: cancel a gateway's open risk-bearing exposure. The
    gateway is NOT halted - it may submit again as soon as the ack arrives.

    `symbol` scopes the cancel to one instrument. It is always emitted, as "" for the
    whole-gateway case, because the handler reads it as `if symbol_filter:` - empty and
    absent mean the same thing to it, and the hand-written builder always sent the key.
    `gateway_id` names whose exposure is cancelled, not who asked. This message only
    ever acts on the caller's own gateway; use risk.kill_switch_gateway for one
    participant acting on another.
    """

    gateway_id: str
    symbol: str = ""
    note: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.note) > 256:
            raise MessageValidationError(
                f"note: length {len(self.note)} exceeds max_len 256"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "KillSwitch":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
            symbol=str(p.get("symbol", "")),
            note=str(p.get("note", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "gateway_id": self.gateway_id,
            "symbol": self.symbol,
        }
        if self.note:
            payload["note"] = self.note
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def is_kill_switch(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_KILL_SWITCH


def make_kill_switch(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = KillSwitch.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_KILL_SWITCH, obj.to_dict())


def make_kill_switch_unchecked(
    *,
    gateway_id: str,
    symbol: str = "",
    note: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_kill_switch``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "gateway_id": str(gateway_id),
        "symbol": str(symbol),
    }
    if note:
        payload["note"] = str(note)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        _TOPIC_KILL_SWITCH_BYTES,
        _msg.dumps(payload),
    ]


def parse_kill_switch(frames: list[bytes]) -> "KillSwitch":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = KillSwitch.from_dict(payload)
    obj.validate()
    return obj


def describe_kill_switch() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _KILL_SWITCH_FIELDS


TOPIC_KILL_SWITCH_ACK = "risk.kill_switch_ack.{gateway_id}"
PREFIX_KILL_SWITCH_ACK = "risk.kill_switch_ack."
_KILL_SWITCH_ACK_RE = re.compile("risk\\.kill_switch_ack\\.(?P<gateway_id>[^.]+)")


_KILL_SWITCH_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "cancelled_orders",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": "AR-0.5: the order ids counted in cancelled_orders, so a caller can tell which orders were hit rather than only how many. A list whose length disagrees with cancelled_orders is itself a detectable defect.",
    },
    {
        "name": "cancelled_quotes",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_quote_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": 'AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote\'s own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list\'s key even when present.',
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class KillSwitchAck:
    """Engine to caller: what the kill switch cancelled.

    The counters are always emitted, as 0 on rejection: the hand-written builder put
    them in the base payload beside `accepted`, and a rejected kill switch cancelled
    nothing. `reason` is likewise always present, as "" on success.
    """

    gateway_id: str
    accepted: bool
    reason: str = ""
    cancelled_orders: int = 0  # unit: dimensionless
    cancelled_order_ids: list[str] = field(default_factory=list)
    cancelled_quotes: int = 0  # unit: dimensionless
    cancelled_quote_order_ids: list[str] = field(default_factory=list)
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if self.cancelled_orders < 0:
            raise MessageValidationError(
                f"cancelled_orders: {self.cancelled_orders!r} must be >= 0"
            )
        if self.cancelled_quotes < 0:
            raise MessageValidationError(
                f"cancelled_quotes: {self.cancelled_quotes!r} must be >= 0"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "KillSwitchAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            reason=str(p.get("reason", "")),
            cancelled_orders=int(p.get("cancelled_orders", 0)),
            cancelled_order_ids=(
                [str(item) for item in p.get("cancelled_order_ids", [])]
            ),
            cancelled_quotes=int(p.get("cancelled_quotes", 0)),
            cancelled_quote_order_ids=(
                [str(item) for item in p.get("cancelled_quote_order_ids", [])]
            ),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "accepted": self.accepted,
            "reason": self.reason,
            "cancelled_orders": self.cancelled_orders,
            "cancelled_order_ids": self.cancelled_order_ids,
            "cancelled_quotes": self.cancelled_quotes,
            "cancelled_quote_order_ids": self.cancelled_quote_order_ids,
        }
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def topic_kill_switch_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.kill_switch_ack.{gateway_id}"


def match_kill_switch_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _KILL_SWITCH_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_kill_switch_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = KillSwitchAck.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_kill_switch_ack(obj.gateway_id), obj.to_dict())


def make_kill_switch_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    reason: str = "",
    cancelled_orders: int = 0,
    cancelled_order_ids: list[str] = [],
    cancelled_quotes: int = 0,
    cancelled_quote_order_ids: list[str] = [],
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_kill_switch_ack``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "accepted": bool(accepted),
        "reason": str(reason),
        "cancelled_orders": int(cancelled_orders),
        "cancelled_order_ids": [str(item) for item in cancelled_order_ids],
        "cancelled_quotes": int(cancelled_quotes),
        "cancelled_quote_order_ids": [str(item) for item in cancelled_quote_order_ids],
    }
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        topic_kill_switch_ack(gateway_id).encode(),
        _msg.dumps(payload),
    ]


def parse_kill_switch_ack(frames: list[bytes]) -> "KillSwitchAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_kill_switch_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_KILL_SWITCH_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = KillSwitchAck.from_dict(payload)
    obj.validate()
    return obj


def describe_kill_switch_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _KILL_SWITCH_ACK_FIELDS


TOPIC_KILL_SWITCH_GATEWAY = "risk.kill_switch_gateway"
_TOPIC_KILL_SWITCH_GATEWAY_BYTES = "risk.kill_switch_gateway".encode()


_KILL_SWITCH_GATEWAY_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "The ADMIN caller; the ack is addressed to this id.",
        "constraints": {"max_len": 32},
    },
    {
        "name": "target_gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "Whose orders and quotes are cancelled.",
        "constraints": {"max_len": 32},
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "Scope the cancel to one instrument; omitted cancels across all.",
        "constraints": {"max_len": 16},
    },
    {
        "name": "quotes_only",
        "type": "bool",
        "unit": None,
        "required": False,
        "doc": "Cancel only the target's quotes, leaving its other resting orders. With `symbol`, this is an admin pulling one market maker's quote on one instrument -- through this ADMIN message rather than by sending the participant's own quote.cancel, which would put the target's name on the audit trail and fail while it is disconnected.",
    },
    {
        "name": "note",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 256},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class KillSwitchGateway:
    """ADMIN to engine: cancel every order and quote belonging to one named
    participant.

    The one message in this group where the caller and the affected gateway are allowed
    to differ. `gateway_id` is the ADMIN making the request - it is what the role and
    connection checks run against, and what addresses the ack - while
    `target_gateway_id` is whose exposure is cancelled. Two fields rather than one
    because they are two different participants, which is exactly what risk.kill_switch
    cannot express.
    """

    gateway_id: str
    target_gateway_id: str
    symbol: str = ""
    quotes_only: bool = False
    note: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.target_gateway_id) > 32:
            raise MessageValidationError(
                f"target_gateway_id: length {len(self.target_gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.note) > 256:
            raise MessageValidationError(
                f"note: length {len(self.note)} exceeds max_len 256"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "KillSwitchGateway":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
            target_gateway_id=str(p["target_gateway_id"]),
            symbol=str(p.get("symbol", "")),
            quotes_only=bool(p.get("quotes_only", False)),
            note=str(p.get("note", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "gateway_id": self.gateway_id,
            "target_gateway_id": self.target_gateway_id,
            "quotes_only": self.quotes_only,
        }
        if self.symbol:
            payload["symbol"] = self.symbol
        if self.note:
            payload["note"] = self.note
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def is_kill_switch_gateway(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_KILL_SWITCH_GATEWAY


def make_kill_switch_gateway(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = KillSwitchGateway.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_KILL_SWITCH_GATEWAY, obj.to_dict())


def make_kill_switch_gateway_unchecked(
    *,
    gateway_id: str,
    target_gateway_id: str,
    symbol: str = "",
    quotes_only: bool = False,
    note: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_kill_switch_gateway``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "gateway_id": str(gateway_id),
        "target_gateway_id": str(target_gateway_id),
        "quotes_only": bool(quotes_only),
    }
    if symbol:
        payload["symbol"] = str(symbol)
    if note:
        payload["note"] = str(note)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        _TOPIC_KILL_SWITCH_GATEWAY_BYTES,
        _msg.dumps(payload),
    ]


def parse_kill_switch_gateway(frames: list[bytes]) -> "KillSwitchGateway":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = KillSwitchGateway.from_dict(payload)
    obj.validate()
    return obj


def describe_kill_switch_gateway() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _KILL_SWITCH_GATEWAY_FIELDS


TOPIC_KILL_SWITCH_GATEWAY_ACK = "risk.kill_switch_gateway_ack.{gateway_id}"
PREFIX_KILL_SWITCH_GATEWAY_ACK = "risk.kill_switch_gateway_ack."
_KILL_SWITCH_GATEWAY_ACK_RE = re.compile(
    "risk\\.kill_switch_gateway_ack\\.(?P<gateway_id>[^.]+)"
)


_KILL_SWITCH_GATEWAY_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "target_gateway_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "Echoed when the cancel was scoped.",
        "constraints": {"max_len": 16},
    },
    {
        "name": "quotes_only",
        "type": "bool",
        "unit": None,
        "required": False,
        "doc": "Echoed: whether only quotes were cancelled.",
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "cancelled_orders",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": "AR-0.5: the order ids counted in cancelled_orders, so a caller can tell which orders were hit rather than only how many. A list whose length disagrees with cancelled_orders is itself a detectable defect.",
    },
    {
        "name": "cancelled_quotes",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_quote_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": 'AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote\'s own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list\'s key even when present.',
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class KillSwitchGatewayAck:
    """Engine to ADMIN: what the gateway-targeted kill switch cancelled.

    `target_gateway_id` is echoed in the body, unlike `gateway_id`, which the topic
    already carries. The two are different participants here, so an ack naming only the
    topic's id would not say who was actually acted on.
    """

    gateway_id: str
    accepted: bool
    target_gateway_id: str = ""
    symbol: str = ""
    quotes_only: bool = False
    reason: str = ""
    cancelled_orders: int = 0  # unit: dimensionless
    cancelled_order_ids: list[str] = field(default_factory=list)
    cancelled_quotes: int = 0  # unit: dimensionless
    cancelled_quote_order_ids: list[str] = field(default_factory=list)
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.target_gateway_id) > 32:
            raise MessageValidationError(
                f"target_gateway_id: length {len(self.target_gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if self.cancelled_orders < 0:
            raise MessageValidationError(
                f"cancelled_orders: {self.cancelled_orders!r} must be >= 0"
            )
        if self.cancelled_quotes < 0:
            raise MessageValidationError(
                f"cancelled_quotes: {self.cancelled_quotes!r} must be >= 0"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "KillSwitchGatewayAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            target_gateway_id=str(p.get("target_gateway_id", "")),
            symbol=str(p.get("symbol", "")),
            quotes_only=bool(p.get("quotes_only", False)),
            reason=str(p.get("reason", "")),
            cancelled_orders=int(p.get("cancelled_orders", 0)),
            cancelled_order_ids=(
                [str(item) for item in p.get("cancelled_order_ids", [])]
            ),
            cancelled_quotes=int(p.get("cancelled_quotes", 0)),
            cancelled_quote_order_ids=(
                [str(item) for item in p.get("cancelled_quote_order_ids", [])]
            ),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "accepted": self.accepted,
            "target_gateway_id": self.target_gateway_id,
            "quotes_only": self.quotes_only,
            "reason": self.reason,
            "cancelled_orders": self.cancelled_orders,
            "cancelled_order_ids": self.cancelled_order_ids,
            "cancelled_quotes": self.cancelled_quotes,
            "cancelled_quote_order_ids": self.cancelled_quote_order_ids,
        }
        if self.symbol:
            payload["symbol"] = self.symbol
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def topic_kill_switch_gateway_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.kill_switch_gateway_ack.{gateway_id}"


def match_kill_switch_gateway_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _KILL_SWITCH_GATEWAY_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_kill_switch_gateway_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = KillSwitchGatewayAck.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_kill_switch_gateway_ack(obj.gateway_id), obj.to_dict())


def make_kill_switch_gateway_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    target_gateway_id: str = "",
    symbol: str = "",
    quotes_only: bool = False,
    reason: str = "",
    cancelled_orders: int = 0,
    cancelled_order_ids: list[str] = [],
    cancelled_quotes: int = 0,
    cancelled_quote_order_ids: list[str] = [],
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_kill_switch_gateway_ack``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "accepted": bool(accepted),
        "target_gateway_id": str(target_gateway_id),
        "quotes_only": bool(quotes_only),
        "reason": str(reason),
        "cancelled_orders": int(cancelled_orders),
        "cancelled_order_ids": [str(item) for item in cancelled_order_ids],
        "cancelled_quotes": int(cancelled_quotes),
        "cancelled_quote_order_ids": [str(item) for item in cancelled_quote_order_ids],
    }
    if symbol:
        payload["symbol"] = str(symbol)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        topic_kill_switch_gateway_ack(gateway_id).encode(),
        _msg.dumps(payload),
    ]


def parse_kill_switch_gateway_ack(frames: list[bytes]) -> "KillSwitchGatewayAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_kill_switch_gateway_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_KILL_SWITCH_GATEWAY_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = KillSwitchGatewayAck.from_dict(payload)
    obj.validate()
    return obj


def describe_kill_switch_gateway_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _KILL_SWITCH_GATEWAY_ACK_FIELDS


TOPIC_GATEWAY_KICK = "risk.gateway_kick"
_TOPIC_GATEWAY_KICK_BYTES = "risk.gateway_kick".encode()


_GATEWAY_KICK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "The ADMIN caller; the ack is addressed to this id.",
        "constraints": {"max_len": 32},
    },
    {
        "name": "target_gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "Whose session is ended. Must be configured, connected, and not the caller.",
        "constraints": {"max_len": 32},
    },
    {
        "name": "note",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "Free-text reason, recorded on the admin monitor and in the bye's reason.",
        "constraints": {"max_len": 256},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class GatewayKick:
    """ADMIN to engine: end one named participant's session. The engine applies that
    participant's configured `disconnect_behaviour`, exactly as for its own
    logout.

    The ADMIN counterpart of system.gateway_disconnect, which names only the gateway it
    ends and so cannot say who asked: sent on another participant's behalf it reached
    the audit trail as that participant's own logout, and an unknown id was ignored
    without an answer (L044). Here `gateway_id` is the ADMIN making the request -- role
    and connection are checked against it, and the ack is addressed to it -- and
    `target_gateway_id` is the session that is ended. The broadcast system.gateway_bye
    names the ADMIN in its `reason`.
    """

    gateway_id: str
    target_gateway_id: str
    note: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.target_gateway_id) > 32:
            raise MessageValidationError(
                f"target_gateway_id: length {len(self.target_gateway_id)} exceeds max_len 32"
            )
        if len(self.note) > 256:
            raise MessageValidationError(
                f"note: length {len(self.note)} exceeds max_len 256"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "GatewayKick":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
            target_gateway_id=str(p["target_gateway_id"]),
            note=str(p.get("note", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "gateway_id": self.gateway_id,
            "target_gateway_id": self.target_gateway_id,
        }
        if self.note:
            payload["note"] = self.note
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def is_gateway_kick(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_GATEWAY_KICK


def make_gateway_kick(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = GatewayKick.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_GATEWAY_KICK, obj.to_dict())


def make_gateway_kick_unchecked(
    *,
    gateway_id: str,
    target_gateway_id: str,
    note: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_gateway_kick``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "gateway_id": str(gateway_id),
        "target_gateway_id": str(target_gateway_id),
    }
    if note:
        payload["note"] = str(note)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        _TOPIC_GATEWAY_KICK_BYTES,
        _msg.dumps(payload),
    ]


def parse_gateway_kick(frames: list[bytes]) -> "GatewayKick":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = GatewayKick.from_dict(payload)
    obj.validate()
    return obj


def describe_gateway_kick() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _GATEWAY_KICK_FIELDS


TOPIC_GATEWAY_KICK_ACK = "risk.gateway_kick_ack.{gateway_id}"
PREFIX_GATEWAY_KICK_ACK = "risk.gateway_kick_ack."
_GATEWAY_KICK_ACK_RE = re.compile("risk\\.gateway_kick_ack\\.(?P<gateway_id>[^.]+)")


_GATEWAY_KICK_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "target_gateway_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class GatewayKickAck:
    """Engine to ADMIN: whether the named session was ended.

    Published after the disconnect's own messages (the bye and any cancels its
    `disconnect_behaviour` makes), so a caller that has the ack finds the target gone
    from system.gateways. A refusal names its reason: `Gateway not configured: X`,
    `Gateway not connected: X`, a caller that is not an ADMIN, or the caller's own id.
    """

    gateway_id: str
    accepted: bool
    target_gateway_id: str = ""
    reason: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.target_gateway_id) > 32:
            raise MessageValidationError(
                f"target_gateway_id: length {len(self.target_gateway_id)} exceeds max_len 32"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "GatewayKickAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            target_gateway_id=str(p.get("target_gateway_id", "")),
            reason=str(p.get("reason", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "accepted": self.accepted,
            "target_gateway_id": self.target_gateway_id,
            "reason": self.reason,
        }
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def topic_gateway_kick_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.gateway_kick_ack.{gateway_id}"


def match_gateway_kick_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _GATEWAY_KICK_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_gateway_kick_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = GatewayKickAck.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_gateway_kick_ack(obj.gateway_id), obj.to_dict())


def make_gateway_kick_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    target_gateway_id: str = "",
    reason: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_gateway_kick_ack``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "accepted": bool(accepted),
        "target_gateway_id": str(target_gateway_id),
        "reason": str(reason),
    }
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        topic_gateway_kick_ack(gateway_id).encode(),
        _msg.dumps(payload),
    ]


def parse_gateway_kick_ack(frames: list[bytes]) -> "GatewayKickAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_gateway_kick_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_GATEWAY_KICK_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = GatewayKickAck.from_dict(payload)
    obj.validate()
    return obj


def describe_gateway_kick_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _GATEWAY_KICK_ACK_FIELDS


TOPIC_KILL_SWITCH_GLOBAL = "risk.kill_switch_global"
_TOPIC_KILL_SWITCH_GLOBAL_BYTES = "risk.kill_switch_global".encode()


_KILL_SWITCH_GLOBAL_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "The ADMIN caller; the ack is addressed to this id.",
        "constraints": {"max_len": 32},
    },
    {
        "name": "note",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 256},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class KillSwitchGlobal:
    """ADMIN to engine: cancel every resting order and quote, for every gateway. The
    full-market emergency stop.

    Distinct from risk.circuit_breaker_halt_all, which halts trading but leaves resting
    orders in place. This one cancels them outright, and does not halt anything - a
    gateway may submit again immediately.
    """

    gateway_id: str
    note: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.note) > 256:
            raise MessageValidationError(
                f"note: length {len(self.note)} exceeds max_len 256"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "KillSwitchGlobal":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
            note=str(p.get("note", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "gateway_id": self.gateway_id,
        }
        if self.note:
            payload["note"] = self.note
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def is_kill_switch_global(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_KILL_SWITCH_GLOBAL


def make_kill_switch_global(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = KillSwitchGlobal.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_KILL_SWITCH_GLOBAL, obj.to_dict())


def make_kill_switch_global_unchecked(
    *,
    gateway_id: str,
    note: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_kill_switch_global``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "gateway_id": str(gateway_id),
    }
    if note:
        payload["note"] = str(note)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        _TOPIC_KILL_SWITCH_GLOBAL_BYTES,
        _msg.dumps(payload),
    ]


def parse_kill_switch_global(frames: list[bytes]) -> "KillSwitchGlobal":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = KillSwitchGlobal.from_dict(payload)
    obj.validate()
    return obj


def describe_kill_switch_global() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _KILL_SWITCH_GLOBAL_FIELDS


TOPIC_KILL_SWITCH_GLOBAL_ACK = "risk.kill_switch_global_ack.{gateway_id}"
PREFIX_KILL_SWITCH_GLOBAL_ACK = "risk.kill_switch_global_ack."
_KILL_SWITCH_GLOBAL_ACK_RE = re.compile(
    "risk\\.kill_switch_global_ack\\.(?P<gateway_id>[^.]+)"
)


_KILL_SWITCH_GLOBAL_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "cancelled_orders",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": "AR-0.5: the order ids counted in cancelled_orders, so a caller can tell which orders were hit rather than only how many. A list whose length disagrees with cancelled_orders is itself a detectable defect.",
    },
    {
        "name": "cancelled_quotes",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_quote_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": 'AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote\'s own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list\'s key even when present.',
    },
    {
        "name": "affected_gateways",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "affected_gateway_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": "AR-0.5: the gateway ids counted in affected_gateways — every gateway that had at least one order or quote leg cancelled by this sweep.",
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class KillSwitchGlobalAck:
    """Engine to ADMIN: what the market-wide kill switch cancelled.

    `affected_gateways` is what distinguishes this ack from the other two: the same two
    counters, plus how many participants they were spread across.
    """

    gateway_id: str
    accepted: bool
    reason: str = ""
    cancelled_orders: int = 0  # unit: dimensionless
    cancelled_order_ids: list[str] = field(default_factory=list)
    cancelled_quotes: int = 0  # unit: dimensionless
    cancelled_quote_order_ids: list[str] = field(default_factory=list)
    affected_gateways: int = 0  # unit: dimensionless
    affected_gateway_ids: list[str] = field(default_factory=list)
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if self.cancelled_orders < 0:
            raise MessageValidationError(
                f"cancelled_orders: {self.cancelled_orders!r} must be >= 0"
            )
        if self.cancelled_quotes < 0:
            raise MessageValidationError(
                f"cancelled_quotes: {self.cancelled_quotes!r} must be >= 0"
            )
        if self.affected_gateways < 0:
            raise MessageValidationError(
                f"affected_gateways: {self.affected_gateways!r} must be >= 0"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "KillSwitchGlobalAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            reason=str(p.get("reason", "")),
            cancelled_orders=int(p.get("cancelled_orders", 0)),
            cancelled_order_ids=(
                [str(item) for item in p.get("cancelled_order_ids", [])]
            ),
            cancelled_quotes=int(p.get("cancelled_quotes", 0)),
            cancelled_quote_order_ids=(
                [str(item) for item in p.get("cancelled_quote_order_ids", [])]
            ),
            affected_gateways=int(p.get("affected_gateways", 0)),
            affected_gateway_ids=(
                [str(item) for item in p.get("affected_gateway_ids", [])]
            ),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "accepted": self.accepted,
            "reason": self.reason,
            "cancelled_orders": self.cancelled_orders,
            "cancelled_order_ids": self.cancelled_order_ids,
            "cancelled_quotes": self.cancelled_quotes,
            "cancelled_quote_order_ids": self.cancelled_quote_order_ids,
            "affected_gateways": self.affected_gateways,
            "affected_gateway_ids": self.affected_gateway_ids,
        }
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def topic_kill_switch_global_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.kill_switch_global_ack.{gateway_id}"


def match_kill_switch_global_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _KILL_SWITCH_GLOBAL_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_kill_switch_global_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = KillSwitchGlobalAck.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_kill_switch_global_ack(obj.gateway_id), obj.to_dict())


def make_kill_switch_global_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    reason: str = "",
    cancelled_orders: int = 0,
    cancelled_order_ids: list[str] = [],
    cancelled_quotes: int = 0,
    cancelled_quote_order_ids: list[str] = [],
    affected_gateways: int = 0,
    affected_gateway_ids: list[str] = [],
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_kill_switch_global_ack``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "accepted": bool(accepted),
        "reason": str(reason),
        "cancelled_orders": int(cancelled_orders),
        "cancelled_order_ids": [str(item) for item in cancelled_order_ids],
        "cancelled_quotes": int(cancelled_quotes),
        "cancelled_quote_order_ids": [str(item) for item in cancelled_quote_order_ids],
        "affected_gateways": int(affected_gateways),
        "affected_gateway_ids": [str(item) for item in affected_gateway_ids],
    }
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        topic_kill_switch_global_ack(gateway_id).encode(),
        _msg.dumps(payload),
    ]


def parse_kill_switch_global_ack(frames: list[bytes]) -> "KillSwitchGlobalAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_kill_switch_global_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_KILL_SWITCH_GLOBAL_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = KillSwitchGlobalAck.from_dict(payload)
    obj.validate()
    return obj


def describe_kill_switch_global_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _KILL_SWITCH_GLOBAL_ACK_FIELDS


TOPIC_BAND = "risk.band.{symbol}"
PREFIX_BAND = "risk.band."
_BAND_RE = re.compile("risk\\.band\\.(?P<symbol>[^.]+)")
_BAND_KIND_VALUES = ("COLLAR",)
BandKind = Literal["COLLAR"]


_BAND_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "kind",
        "type": "enum",
        "unit": None,
        "required": True,
        "doc": "",
        "values": _BAND_KIND_VALUES,
    },
    {
        "name": "tick_decimals",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "Decimal scale of the `*_ticks` prices in this message (1 tick = 10^-tick_decimals) -- the symbol's. Every message that carries a tick price carries its scale, so a reader of one line can turn it into money without guessing.",
        "constraints": {"ge": 0, "le": 9},
    },
    {
        "name": "reference_price_ticks",
        "type": "ticks",
        "unit": "ticks",
        "required": True,
        "doc": "The static band's reference (last close or the config seed).",
    },
    {
        "name": "static_low_ticks",
        "type": "ticks",
        "unit": "ticks",
        "required": True,
        "doc": "",
    },
    {
        "name": "static_high_ticks",
        "type": "ticks",
        "unit": "ticks",
        "required": True,
        "doc": "",
    },
    {
        "name": "dynamic_band_pct",
        "type": "float",
        "unit": "dimensionless",
        "required": True,
        "doc": "The dynamic band's half-width as a fraction of the last trade price (0.02 = 2 %).",
        "constraints": {"ge": 0},
    },
)


@dataclass(frozen=True, slots=True)
class Band:
    """A symbol's collar, as the engine will apply it: published once per collared
    symbol at startup (a reference reload leaves collars as they are). The static
    band is fixed from these; the dynamic band is `dynamic_band_pct` around each
    last trade price, so a reader derives it from the trades rather than from a
    message per trade. Circuit-breaker corridors travel on
    circuit_breaker.halt/extend.
    """

    symbol: str
    kind: BandKind
    reference_price_ticks: int  # unit: ticks
    static_low_ticks: int  # unit: ticks
    static_high_ticks: int  # unit: ticks
    dynamic_band_pct: float  # unit: dimensionless
    tick_decimals: int | None = None  # unit: dimensionless

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if self.kind not in _BAND_KIND_VALUES:
            raise MessageValidationError(
                f"kind: {self.kind!r} is not one of {_BAND_KIND_VALUES!r}"
            )
        if self.tick_decimals is not None:
            if self.tick_decimals < 0:
                raise MessageValidationError(
                    f"tick_decimals: {self.tick_decimals!r} must be >= 0"
                )
            if self.tick_decimals > 9:
                raise MessageValidationError(
                    f"tick_decimals: {self.tick_decimals!r} must be <= 9"
                )
        if self.dynamic_band_pct < 0:
            raise MessageValidationError(
                f"dynamic_band_pct: {self.dynamic_band_pct!r} must be >= 0"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "Band":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            symbol=str(p["symbol"]),
            kind=cast(BandKind, str(p["kind"])),
            tick_decimals=(
                None if p.get("tick_decimals") is None else int(p["tick_decimals"])
            ),
            reference_price_ticks=_as_ticks(p["reference_price_ticks"]),
            static_low_ticks=_as_ticks(p["static_low_ticks"]),
            static_high_ticks=_as_ticks(p["static_high_ticks"]),
            dynamic_band_pct=float(p["dynamic_band_pct"]),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "symbol": self.symbol,
            "kind": self.kind,
            "reference_price_ticks": self.reference_price_ticks,
            "static_low_ticks": self.static_low_ticks,
            "static_high_ticks": self.static_high_ticks,
            "dynamic_band_pct": self.dynamic_band_pct,
        }
        if self.tick_decimals is not None:
            payload["tick_decimals"] = self.tick_decimals
        return payload


def topic_band(symbol: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.band.{symbol}"


def match_band(topic: str) -> str | None:
    """Return ``symbol`` when ``topic`` matches, else None."""
    m = _BAND_RE.fullmatch(topic)
    return m.group("symbol") if m else None


def make_band(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = Band.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_band(obj.symbol), obj.to_dict())


def make_band_unchecked(
    *,
    symbol: str,
    kind: BandKind,
    reference_price_ticks: int,
    static_low_ticks: int,
    static_high_ticks: int,
    dynamic_band_pct: float,
    tick_decimals: int | None = None,
) -> list[bytes]:
    """Identical frames to ``make_band``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "symbol": str(symbol),
        "kind": str(kind),
        "reference_price_ticks": _as_ticks(reference_price_ticks),
        "static_low_ticks": _as_ticks(static_low_ticks),
        "static_high_ticks": _as_ticks(static_high_ticks),
        "dynamic_band_pct": float(dynamic_band_pct),
    }
    if tick_decimals is not None:
        payload["tick_decimals"] = int(tick_decimals)
    return [
        topic_band(symbol).encode(),
        _msg.dumps(payload),
    ]


def parse_band(frames: list[bytes]) -> "Band":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_band(topic)
    if matched is None:
        raise MessageValidationError(f"topic {topic!r} is not {TOPIC_BAND!r}")
    payload = {**payload, "symbol": matched}
    obj = Band.from_dict(payload)
    obj.validate()
    return obj


def describe_band() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _BAND_FIELDS


TOPIC_SYMBOL_HALT = "risk.symbol_halt"
_TOPIC_SYMBOL_HALT_BYTES = "risk.symbol_halt".encode()


_SYMBOL_HALT_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "level",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "A configured circuit-breaker level; omitted halts indefinitely.",
        "constraints": {"max_len": 32},
    },
    {
        "name": "note",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 256},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class SymbolHalt:
    """ADMIN to engine: halt trading on one instrument.

    With `level` naming one of the symbol's configured circuit_breaker.levels, the halt
    runs through the same CircuitBreakerState.activate() state machine a price-triggered
    halt uses - so it gets a real resume_at_ns and ACE corridor, and the normal circuit-
    breaker tick resumes it. Without one the halt is indefinite, cleared only by an
    explicit risk.symbol_resume. The engine rejects a level for a symbol that has no
    circuit breaker configured.
    """

    gateway_id: str
    symbol: str
    level: str = ""
    note: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.level) > 32:
            raise MessageValidationError(
                f"level: length {len(self.level)} exceeds max_len 32"
            )
        if len(self.note) > 256:
            raise MessageValidationError(
                f"note: length {len(self.note)} exceeds max_len 256"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "SymbolHalt":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
            symbol=str(p["symbol"]),
            level=str(p.get("level", "")),
            note=str(p.get("note", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "gateway_id": self.gateway_id,
            "symbol": self.symbol,
        }
        if self.level:
            payload["level"] = self.level
        if self.note:
            payload["note"] = self.note
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def is_symbol_halt(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_SYMBOL_HALT


def make_symbol_halt(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = SymbolHalt.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_SYMBOL_HALT, obj.to_dict())


def make_symbol_halt_unchecked(
    *,
    gateway_id: str,
    symbol: str,
    level: str = "",
    note: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_symbol_halt``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "gateway_id": str(gateway_id),
        "symbol": str(symbol),
    }
    if level:
        payload["level"] = str(level)
    if note:
        payload["note"] = str(note)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        _TOPIC_SYMBOL_HALT_BYTES,
        _msg.dumps(payload),
    ]


def parse_symbol_halt(frames: list[bytes]) -> "SymbolHalt":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = SymbolHalt.from_dict(payload)
    obj.validate()
    return obj


def describe_symbol_halt() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _SYMBOL_HALT_FIELDS


TOPIC_SYMBOL_HALT_ACK = "risk.symbol_halt_ack.{gateway_id}"
PREFIX_SYMBOL_HALT_ACK = "risk.symbol_halt_ack."
_SYMBOL_HALT_ACK_RE = re.compile("risk\\.symbol_halt_ack\\.(?P<gateway_id>[^.]+)")


_SYMBOL_HALT_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "cancelled_quotes",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "Quotes pulled because the instrument stopped trading.",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_quote_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": 'AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote\'s own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list\'s key even when present.',
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class SymbolHaltAck:
    """Engine to ADMIN: the per-symbol halt's outcome.

    `symbol` is echoed in the body. It is what tells two concurrent halt acks for one
    gateway apart - the reason risk.kill_switch needed a command_id and this did not.
    """

    gateway_id: str
    accepted: bool
    symbol: str = ""
    reason: str = ""
    cancelled_quotes: int = 0  # unit: dimensionless
    cancelled_quote_order_ids: list[str] = field(default_factory=list)
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if self.cancelled_quotes < 0:
            raise MessageValidationError(
                f"cancelled_quotes: {self.cancelled_quotes!r} must be >= 0"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "SymbolHaltAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            symbol=str(p.get("symbol", "")),
            reason=str(p.get("reason", "")),
            cancelled_quotes=int(p.get("cancelled_quotes", 0)),
            cancelled_quote_order_ids=(
                [str(item) for item in p.get("cancelled_quote_order_ids", [])]
            ),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "accepted": self.accepted,
            "symbol": self.symbol,
            "reason": self.reason,
            "cancelled_quotes": self.cancelled_quotes,
            "cancelled_quote_order_ids": self.cancelled_quote_order_ids,
        }
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def topic_symbol_halt_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.symbol_halt_ack.{gateway_id}"


def match_symbol_halt_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _SYMBOL_HALT_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_symbol_halt_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = SymbolHaltAck.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_symbol_halt_ack(obj.gateway_id), obj.to_dict())


def make_symbol_halt_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    symbol: str = "",
    reason: str = "",
    cancelled_quotes: int = 0,
    cancelled_quote_order_ids: list[str] = [],
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_symbol_halt_ack``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "accepted": bool(accepted),
        "symbol": str(symbol),
        "reason": str(reason),
        "cancelled_quotes": int(cancelled_quotes),
        "cancelled_quote_order_ids": [str(item) for item in cancelled_quote_order_ids],
    }
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        topic_symbol_halt_ack(gateway_id).encode(),
        _msg.dumps(payload),
    ]


def parse_symbol_halt_ack(frames: list[bytes]) -> "SymbolHaltAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_symbol_halt_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_SYMBOL_HALT_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = SymbolHaltAck.from_dict(payload)
    obj.validate()
    return obj


def describe_symbol_halt_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _SYMBOL_HALT_ACK_FIELDS


TOPIC_SYMBOL_RESUME = "risk.symbol_resume"
_TOPIC_SYMBOL_RESUME_BYTES = "risk.symbol_resume".encode()


_SYMBOL_RESUME_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "note",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 256},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class SymbolResume:
    """ADMIN to engine: resume trading on one halted instrument."""

    gateway_id: str
    symbol: str
    note: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.note) > 256:
            raise MessageValidationError(
                f"note: length {len(self.note)} exceeds max_len 256"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "SymbolResume":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
            symbol=str(p["symbol"]),
            note=str(p.get("note", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "gateway_id": self.gateway_id,
            "symbol": self.symbol,
        }
        if self.note:
            payload["note"] = self.note
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def is_symbol_resume(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_SYMBOL_RESUME


def make_symbol_resume(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = SymbolResume.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_SYMBOL_RESUME, obj.to_dict())


def make_symbol_resume_unchecked(
    *,
    gateway_id: str,
    symbol: str,
    note: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_symbol_resume``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "gateway_id": str(gateway_id),
        "symbol": str(symbol),
    }
    if note:
        payload["note"] = str(note)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        _TOPIC_SYMBOL_RESUME_BYTES,
        _msg.dumps(payload),
    ]


def parse_symbol_resume(frames: list[bytes]) -> "SymbolResume":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = SymbolResume.from_dict(payload)
    obj.validate()
    return obj


def describe_symbol_resume() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _SYMBOL_RESUME_FIELDS


TOPIC_SYMBOL_RESUME_ACK = "risk.symbol_resume_ack.{gateway_id}"
PREFIX_SYMBOL_RESUME_ACK = "risk.symbol_resume_ack."
_SYMBOL_RESUME_ACK_RE = re.compile("risk\\.symbol_resume_ack\\.(?P<gateway_id>[^.]+)")


_SYMBOL_RESUME_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class SymbolResumeAck:
    """Engine to ADMIN: the per-symbol resume's outcome.

    No counters: a resume cancels nothing. The one ack in this family that carries only
    an outcome and the symbol it applies to.
    """

    gateway_id: str
    accepted: bool
    symbol: str = ""
    reason: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "SymbolResumeAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            symbol=str(p.get("symbol", "")),
            reason=str(p.get("reason", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "accepted": self.accepted,
            "symbol": self.symbol,
            "reason": self.reason,
        }
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def topic_symbol_resume_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.symbol_resume_ack.{gateway_id}"


def match_symbol_resume_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _SYMBOL_RESUME_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_symbol_resume_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = SymbolResumeAck.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_symbol_resume_ack(obj.gateway_id), obj.to_dict())


def make_symbol_resume_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    symbol: str = "",
    reason: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_symbol_resume_ack``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "accepted": bool(accepted),
        "symbol": str(symbol),
        "reason": str(reason),
    }
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        topic_symbol_resume_ack(gateway_id).encode(),
        _msg.dumps(payload),
    ]


def parse_symbol_resume_ack(frames: list[bytes]) -> "SymbolResumeAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_symbol_resume_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_SYMBOL_RESUME_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = SymbolResumeAck.from_dict(payload)
    obj.validate()
    return obj


def describe_symbol_resume_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _SYMBOL_RESUME_ACK_FIELDS


TOPIC_CANCEL_SYMBOL = "risk.cancel_symbol"
_TOPIC_CANCEL_SYMBOL_BYTES = "risk.cancel_symbol".encode()


_CANCEL_SYMBOL_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "note",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 256},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class CancelSymbol:
    """ADMIN to engine: cancel every resting order for one instrument, across every
    gateway.

    The instrument-scoped counterpart to risk.kill_switch's gateway-scoped sweep: that
    one cancels one gateway across all symbols, this one cancels one symbol across all
    gateways. Neither halts anything - trading may resume immediately.
    """

    gateway_id: str
    symbol: str
    note: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.note) > 256:
            raise MessageValidationError(
                f"note: length {len(self.note)} exceeds max_len 256"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "CancelSymbol":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
            symbol=str(p["symbol"]),
            note=str(p.get("note", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "gateway_id": self.gateway_id,
            "symbol": self.symbol,
        }
        if self.note:
            payload["note"] = self.note
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def is_cancel_symbol(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_CANCEL_SYMBOL


def make_cancel_symbol(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = CancelSymbol.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_CANCEL_SYMBOL, obj.to_dict())


def make_cancel_symbol_unchecked(
    *,
    gateway_id: str,
    symbol: str,
    note: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_cancel_symbol``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "gateway_id": str(gateway_id),
        "symbol": str(symbol),
    }
    if note:
        payload["note"] = str(note)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        _TOPIC_CANCEL_SYMBOL_BYTES,
        _msg.dumps(payload),
    ]


def parse_cancel_symbol(frames: list[bytes]) -> "CancelSymbol":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = CancelSymbol.from_dict(payload)
    obj.validate()
    return obj


def describe_cancel_symbol() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _CANCEL_SYMBOL_FIELDS


TOPIC_CANCEL_SYMBOL_ACK = "risk.cancel_symbol_ack.{gateway_id}"
PREFIX_CANCEL_SYMBOL_ACK = "risk.cancel_symbol_ack."
_CANCEL_SYMBOL_ACK_RE = re.compile("risk\\.cancel_symbol_ack\\.(?P<gateway_id>[^.]+)")


_CANCEL_SYMBOL_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "cancelled_orders",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": "AR-0.5: the order ids counted in cancelled_orders, so a caller can tell which orders were hit rather than only how many. A list whose length disagrees with cancelled_orders is itself a detectable defect.",
    },
    {
        "name": "cancelled_quotes",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_quote_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": 'AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote\'s own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list\'s key even when present.',
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class CancelSymbolAck:
    """Engine to ADMIN: what the symbol-wide mass cancel removed."""

    gateway_id: str
    accepted: bool
    symbol: str = ""
    reason: str = ""
    cancelled_orders: int = 0  # unit: dimensionless
    cancelled_order_ids: list[str] = field(default_factory=list)
    cancelled_quotes: int = 0  # unit: dimensionless
    cancelled_quote_order_ids: list[str] = field(default_factory=list)
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if self.cancelled_orders < 0:
            raise MessageValidationError(
                f"cancelled_orders: {self.cancelled_orders!r} must be >= 0"
            )
        if self.cancelled_quotes < 0:
            raise MessageValidationError(
                f"cancelled_quotes: {self.cancelled_quotes!r} must be >= 0"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "CancelSymbolAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            symbol=str(p.get("symbol", "")),
            reason=str(p.get("reason", "")),
            cancelled_orders=int(p.get("cancelled_orders", 0)),
            cancelled_order_ids=(
                [str(item) for item in p.get("cancelled_order_ids", [])]
            ),
            cancelled_quotes=int(p.get("cancelled_quotes", 0)),
            cancelled_quote_order_ids=(
                [str(item) for item in p.get("cancelled_quote_order_ids", [])]
            ),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "accepted": self.accepted,
            "symbol": self.symbol,
            "reason": self.reason,
            "cancelled_orders": self.cancelled_orders,
            "cancelled_order_ids": self.cancelled_order_ids,
            "cancelled_quotes": self.cancelled_quotes,
            "cancelled_quote_order_ids": self.cancelled_quote_order_ids,
        }
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def topic_cancel_symbol_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.cancel_symbol_ack.{gateway_id}"


def match_cancel_symbol_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _CANCEL_SYMBOL_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_cancel_symbol_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = CancelSymbolAck.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_cancel_symbol_ack(obj.gateway_id), obj.to_dict())


def make_cancel_symbol_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    symbol: str = "",
    reason: str = "",
    cancelled_orders: int = 0,
    cancelled_order_ids: list[str] = [],
    cancelled_quotes: int = 0,
    cancelled_quote_order_ids: list[str] = [],
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_cancel_symbol_ack``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "accepted": bool(accepted),
        "symbol": str(symbol),
        "reason": str(reason),
        "cancelled_orders": int(cancelled_orders),
        "cancelled_order_ids": [str(item) for item in cancelled_order_ids],
        "cancelled_quotes": int(cancelled_quotes),
        "cancelled_quote_order_ids": [str(item) for item in cancelled_quote_order_ids],
    }
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        topic_cancel_symbol_ack(gateway_id).encode(),
        _msg.dumps(payload),
    ]


def parse_cancel_symbol_ack(frames: list[bytes]) -> "CancelSymbolAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_cancel_symbol_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_CANCEL_SYMBOL_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = CancelSymbolAck.from_dict(payload)
    obj.validate()
    return obj


def describe_cancel_symbol_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _CANCEL_SYMBOL_ACK_FIELDS


TOPIC_FORCE_UNCROSS = "risk.force_uncross"
_TOPIC_FORCE_UNCROSS_BYTES = "risk.force_uncross".encode()


_FORCE_UNCROSS_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "price",
        "type": "float",
        "unit": "display_price",
        "required": False,
        "doc": "Operator print price; null opens at the computed equilibrium.",
        "constraints": {"gt": 0},
    },
    {
        "name": "dry_run",
        "type": "bool",
        "unit": None,
        "required": False,
        "doc": "Peek the indicative print without changing any state.",
    },
    {
        "name": "note",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "Free-text reason, recorded on the admin monitor.",
        "constraints": {"max_len": 256},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class ForceUncross:
    """ADMIN to engine: force one symbol to uncross now, optionally asserting the
    print price, and clear any halt in the same step. The operational recovery for
    an auction that failed to discover a price - see risk.cancel_symbol for the
    "abandon and re-collect" alternative.

    `price` is null to open at the naturally computed equilibrium, or a value to assert
    an operator opening price when no natural equilibrium exists (a failed-auction
    recovery). It is nullable rather than a sentinel because "no price given" and "a
    price of zero" are different requests, exactly as auction.result's `eq_price` is
    null-not-zero. `dry_run` peeks the indicative print without mutating any state: no
    halt is cleared, no uncross runs. It is the on-demand replacement for the
    auction.indicative feed, which is push-only and skips halted symbols, so an operator
    would otherwise set `price` blind.
    """

    gateway_id: str
    symbol: str
    price: float | None = None  # unit: display_price
    dry_run: bool = False
    note: str = ""
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if self.price is not None:
            if self.price <= 0:
                raise MessageValidationError(f"price: {self.price!r} must be > 0")
        if len(self.note) > 256:
            raise MessageValidationError(
                f"note: length {len(self.note)} exceeds max_len 256"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "ForceUncross":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
            symbol=str(p["symbol"]),
            price=None if p.get("price") is None else float(p["price"]),
            dry_run=bool(p.get("dry_run", False)),
            note=str(p.get("note", "")),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "gateway_id": self.gateway_id,
            "symbol": self.symbol,
            "dry_run": self.dry_run,
        }
        if self.price is not None:
            payload["price"] = self.price
        if self.note:
            payload["note"] = self.note
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def is_force_uncross(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_FORCE_UNCROSS


def make_force_uncross(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = ForceUncross.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_FORCE_UNCROSS, obj.to_dict())


def make_force_uncross_unchecked(
    *,
    gateway_id: str,
    symbol: str,
    price: float | None = None,
    dry_run: bool = False,
    note: str = "",
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_force_uncross``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "gateway_id": str(gateway_id),
        "symbol": str(symbol),
        "dry_run": bool(dry_run),
    }
    if price is not None:
        payload["price"] = float(price)
    if note:
        payload["note"] = str(note)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        _TOPIC_FORCE_UNCROSS_BYTES,
        _msg.dumps(payload),
    ]


def parse_force_uncross(frames: list[bytes]) -> "ForceUncross":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = ForceUncross.from_dict(payload)
    obj.validate()
    return obj


def describe_force_uncross() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _FORCE_UNCROSS_FIELDS


TOPIC_FORCE_UNCROSS_ACK = "risk.force_uncross_ack.{gateway_id}"
PREFIX_FORCE_UNCROSS_ACK = "risk.force_uncross_ack."
_FORCE_UNCROSS_ACK_RE = re.compile("risk\\.force_uncross_ack\\.(?P<gateway_id>[^.]+)")
_FORCE_UNCROSS_ACK_IMBALANCE_SIDE_VALUES = ("BUY", "SELL")
ForceUncrossAckImbalanceSide = Literal["BUY", "SELL"]


_FORCE_UNCROSS_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "symbol",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 16},
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "dry_run",
        "type": "bool",
        "unit": None,
        "required": False,
        "doc": "True when this ack answers a peek rather than a live uncross.",
    },
    {
        "name": "indicative_price",
        "type": "float",
        "unit": "display_price",
        "required": False,
        "doc": "Indicative equilibrium, or null if the book would not cross.",
        "constraints": {"gt": 0},
    },
    {
        "name": "indicative_qty",
        "type": "int",
        "unit": "shares",
        "required": False,
        "doc": "Quantity that would execute at the indicative price.",
        "constraints": {"ge": 0},
    },
    {
        "name": "surplus",
        "type": "int",
        "unit": "shares",
        "required": False,
        "doc": "Surplus on `imbalance_side`; zero when balanced.",
        "constraints": {"ge": 0},
    },
    {
        "name": "imbalance_side",
        "type": "enum",
        "unit": None,
        "required": False,
        "doc": "Which side would be left unfilled; absent when balanced.",
        "values": _FORCE_UNCROSS_ACK_IMBALANCE_SIDE_VALUES,
    },
    {
        "name": "printed_price",
        "type": "float",
        "unit": "display_price",
        "required": False,
        "doc": "Live-run print price, or null on a dry run or rejection.",
        "constraints": {"gt": 0},
    },
    {
        "name": "traded_qty",
        "type": "int",
        "unit": "shares",
        "required": False,
        "doc": "Quantity that actually executed on a live run.",
        "constraints": {"ge": 0},
    },
    {
        "name": "command_id",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 64},
    },
)


@dataclass(frozen=True, slots=True)
class ForceUncrossAck:
    """Engine to ADMIN: the outcome of a force-uncross. On a dry run it carries the
    indicative figures only; on a live run it also reports what actually printed.

    `indicative_*` mirror auction.indicative: `indicative_price` is null when the book
    would not cross. `printed_price` and `traded_qty` are the live-run outcome and stay
    at null/zero on a dry run or a rejection.
    """

    gateway_id: str
    accepted: bool
    symbol: str = ""
    reason: str = ""
    dry_run: bool = False
    indicative_price: float | None = None  # unit: display_price
    indicative_qty: int = 0  # unit: shares
    surplus: int = 0  # unit: shares
    imbalance_side: ForceUncrossAckImbalanceSide | None = None
    printed_price: float | None = None  # unit: display_price
    traded_qty: int = 0  # unit: shares
    command_id: str = ""

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.symbol) > 16:
            raise MessageValidationError(
                f"symbol: length {len(self.symbol)} exceeds max_len 16"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if self.indicative_price is not None:
            if self.indicative_price <= 0:
                raise MessageValidationError(
                    f"indicative_price: {self.indicative_price!r} must be > 0"
                )
        if self.indicative_qty < 0:
            raise MessageValidationError(
                f"indicative_qty: {self.indicative_qty!r} must be >= 0"
            )
        if self.surplus < 0:
            raise MessageValidationError(f"surplus: {self.surplus!r} must be >= 0")
        if self.imbalance_side is not None:
            if self.imbalance_side not in _FORCE_UNCROSS_ACK_IMBALANCE_SIDE_VALUES:
                raise MessageValidationError(
                    f"imbalance_side: {self.imbalance_side!r} is not one of {_FORCE_UNCROSS_ACK_IMBALANCE_SIDE_VALUES!r}"
                )
        if self.printed_price is not None:
            if self.printed_price <= 0:
                raise MessageValidationError(
                    f"printed_price: {self.printed_price!r} must be > 0"
                )
        if self.traded_qty < 0:
            raise MessageValidationError(
                f"traded_qty: {self.traded_qty!r} must be >= 0"
            )
        if len(self.command_id) > 64:
            raise MessageValidationError(
                f"command_id: length {len(self.command_id)} exceeds max_len 64"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "ForceUncrossAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            symbol=str(p.get("symbol", "")),
            reason=str(p.get("reason", "")),
            dry_run=bool(p.get("dry_run", False)),
            indicative_price=(
                None
                if p.get("indicative_price") is None
                else float(p["indicative_price"])
            ),
            indicative_qty=int(p.get("indicative_qty", 0)),
            surplus=int(p.get("surplus", 0)),
            imbalance_side=(
                None
                if p.get("imbalance_side") is None
                else cast(ForceUncrossAckImbalanceSide, str(p["imbalance_side"]))
            ),
            printed_price=(
                None if p.get("printed_price") is None else float(p["printed_price"])
            ),
            traded_qty=int(p.get("traded_qty", 0)),
            command_id=str(p.get("command_id", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        payload: dict[str, Any] = {
            "accepted": self.accepted,
            "symbol": self.symbol,
            "reason": self.reason,
            "dry_run": self.dry_run,
            "indicative_price": self.indicative_price,
            "indicative_qty": self.indicative_qty,
            "surplus": self.surplus,
            "printed_price": self.printed_price,
            "traded_qty": self.traded_qty,
        }
        if self.imbalance_side is not None:
            payload["imbalance_side"] = self.imbalance_side
        if self.command_id:
            payload["command_id"] = self.command_id
        return payload


def topic_force_uncross_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.force_uncross_ack.{gateway_id}"


def match_force_uncross_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _FORCE_UNCROSS_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_force_uncross_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = ForceUncrossAck.from_dict(kw)
    obj.validate()
    return _msg.encode(topic_force_uncross_ack(obj.gateway_id), obj.to_dict())


def make_force_uncross_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    symbol: str = "",
    reason: str = "",
    dry_run: bool = False,
    indicative_price: float | None = None,
    indicative_qty: int = 0,
    surplus: int = 0,
    imbalance_side: ForceUncrossAckImbalanceSide | None = None,
    printed_price: float | None = None,
    traded_qty: int = 0,
    command_id: str = "",
) -> list[bytes]:
    """Identical frames to ``make_force_uncross_ack``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    payload: dict[str, Any] = {
        "accepted": bool(accepted),
        "symbol": str(symbol),
        "reason": str(reason),
        "dry_run": bool(dry_run),
        "indicative_price": (
            None if indicative_price is None else float(indicative_price)
        ),
        "indicative_qty": int(indicative_qty),
        "surplus": int(surplus),
        "printed_price": None if printed_price is None else float(printed_price),
        "traded_qty": int(traded_qty),
    }
    if imbalance_side is not None:
        payload["imbalance_side"] = str(imbalance_side)
    if command_id:
        payload["command_id"] = str(command_id)
    return [
        topic_force_uncross_ack(gateway_id).encode(),
        _msg.dumps(payload),
    ]


def parse_force_uncross_ack(frames: list[bytes]) -> "ForceUncrossAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_force_uncross_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_FORCE_UNCROSS_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = ForceUncrossAck.from_dict(payload)
    obj.validate()
    return obj


def describe_force_uncross_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _FORCE_UNCROSS_ACK_FIELDS


TOPIC_CIRCUIT_BREAKER_HALT_ALL = "risk.circuit_breaker_halt_all"
_TOPIC_CIRCUIT_BREAKER_HALT_ALL_BYTES = "risk.circuit_breaker_halt_all".encode()


_CIRCUIT_BREAKER_HALT_ALL_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
)


@dataclass(frozen=True, slots=True)
class CircuitBreakerHaltAll:
    """ADMIN to engine: halt trading on every known symbol.

    Halts, and leaves resting orders in place. risk.kill_switch_global is the other
    market-wide stop and does the opposite - it cancels everything and halts nothing.
    The pair is the reason both exist. Carries no note and no command_id, on either
    side. See the block comment above this group.
    """

    gateway_id: str

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "CircuitBreakerHaltAll":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        return {
            "gateway_id": self.gateway_id,
        }


def is_circuit_breaker_halt_all(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_CIRCUIT_BREAKER_HALT_ALL


def make_circuit_breaker_halt_all(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = CircuitBreakerHaltAll.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_CIRCUIT_BREAKER_HALT_ALL, obj.to_dict())


def make_circuit_breaker_halt_all_unchecked(
    *,
    gateway_id: str,
) -> list[bytes]:
    """Identical frames to ``make_circuit_breaker_halt_all``, without ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    return [
        _TOPIC_CIRCUIT_BREAKER_HALT_ALL_BYTES,
        _msg.dumps(
            {
                "gateway_id": str(gateway_id),
            }
        ),
    ]


def parse_circuit_breaker_halt_all(frames: list[bytes]) -> "CircuitBreakerHaltAll":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = CircuitBreakerHaltAll.from_dict(payload)
    obj.validate()
    return obj


def describe_circuit_breaker_halt_all() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _CIRCUIT_BREAKER_HALT_ALL_FIELDS


TOPIC_CIRCUIT_BREAKER_HALT_ALL_ACK = "risk.circuit_breaker_halt_all_ack.{gateway_id}"
PREFIX_CIRCUIT_BREAKER_HALT_ALL_ACK = "risk.circuit_breaker_halt_all_ack."
_CIRCUIT_BREAKER_HALT_ALL_ACK_RE = re.compile(
    "risk\\.circuit_breaker_halt_all_ack\\.(?P<gateway_id>[^.]+)"
)


_CIRCUIT_BREAKER_HALT_ALL_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "halted_symbols",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "halted_symbol_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": "AR-0.5: the symbols counted in halted_symbols, by name.",
    },
    {
        "name": "cancelled_quotes",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "cancelled_quote_order_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": 'AR-0.5: the order ids counted in cancelled_quotes. Named "*_order_ids" rather than "*_quote_ids" on purpose: cancelled_quotes has always counted cancelled quote LEGS, each an independent Order with its own order_id, not quote objects — a quote\'s own quote_id is client-supplied and optional (see quote.yaml), so it cannot serve as this list\'s key even when present.',
    },
)


@dataclass(frozen=True, slots=True)
class CircuitBreakerHaltAllAck:
    """Engine to ADMIN: how wide the market-wide halt reached."""

    gateway_id: str
    accepted: bool
    reason: str = ""
    halted_symbols: int = 0  # unit: dimensionless
    halted_symbol_ids: list[str] = field(default_factory=list)
    cancelled_quotes: int = 0  # unit: dimensionless
    cancelled_quote_order_ids: list[str] = field(default_factory=list)

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if self.halted_symbols < 0:
            raise MessageValidationError(
                f"halted_symbols: {self.halted_symbols!r} must be >= 0"
            )
        if self.cancelled_quotes < 0:
            raise MessageValidationError(
                f"cancelled_quotes: {self.cancelled_quotes!r} must be >= 0"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "CircuitBreakerHaltAllAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            reason=str(p.get("reason", "")),
            halted_symbols=int(p.get("halted_symbols", 0)),
            halted_symbol_ids=[str(item) for item in p.get("halted_symbol_ids", [])],
            cancelled_quotes=int(p.get("cancelled_quotes", 0)),
            cancelled_quote_order_ids=(
                [str(item) for item in p.get("cancelled_quote_order_ids", [])]
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        return {
            "accepted": self.accepted,
            "reason": self.reason,
            "halted_symbols": self.halted_symbols,
            "halted_symbol_ids": self.halted_symbol_ids,
            "cancelled_quotes": self.cancelled_quotes,
            "cancelled_quote_order_ids": self.cancelled_quote_order_ids,
        }


def topic_circuit_breaker_halt_all_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.circuit_breaker_halt_all_ack.{gateway_id}"


def match_circuit_breaker_halt_all_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _CIRCUIT_BREAKER_HALT_ALL_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_circuit_breaker_halt_all_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = CircuitBreakerHaltAllAck.from_dict(kw)
    obj.validate()
    return _msg.encode(
        topic_circuit_breaker_halt_all_ack(obj.gateway_id), obj.to_dict()
    )


def make_circuit_breaker_halt_all_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    reason: str = "",
    halted_symbols: int = 0,
    halted_symbol_ids: list[str] = [],
    cancelled_quotes: int = 0,
    cancelled_quote_order_ids: list[str] = [],
) -> list[bytes]:
    """Identical frames to ``make_circuit_breaker_halt_all_ack``, without
    ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    return [
        topic_circuit_breaker_halt_all_ack(gateway_id).encode(),
        _msg.dumps(
            {
                "accepted": bool(accepted),
                "reason": str(reason),
                "halted_symbols": int(halted_symbols),
                "halted_symbol_ids": [str(item) for item in halted_symbol_ids],
                "cancelled_quotes": int(cancelled_quotes),
                "cancelled_quote_order_ids": [
                    str(item) for item in cancelled_quote_order_ids
                ],
            }
        ),
    ]


def parse_circuit_breaker_halt_all_ack(
    frames: list[bytes],
) -> "CircuitBreakerHaltAllAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_circuit_breaker_halt_all_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_CIRCUIT_BREAKER_HALT_ALL_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = CircuitBreakerHaltAllAck.from_dict(payload)
    obj.validate()
    return obj


def describe_circuit_breaker_halt_all_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _CIRCUIT_BREAKER_HALT_ALL_ACK_FIELDS


TOPIC_CIRCUIT_BREAKER_RESUME_ALL = "risk.circuit_breaker_resume_all"
_TOPIC_CIRCUIT_BREAKER_RESUME_ALL_BYTES = "risk.circuit_breaker_resume_all".encode()


_CIRCUIT_BREAKER_RESUME_ALL_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
)


@dataclass(frozen=True, slots=True)
class CircuitBreakerResumeAll:
    """ADMIN to engine: resume every symbol halted by the market-wide halt."""

    gateway_id: str

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "CircuitBreakerResumeAll":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p["gateway_id"]),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        return {
            "gateway_id": self.gateway_id,
        }


def is_circuit_breaker_resume_all(topic: str) -> bool:
    """True when ``topic`` is this message's topic."""
    return topic == TOPIC_CIRCUIT_BREAKER_RESUME_ALL


def make_circuit_breaker_resume_all(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = CircuitBreakerResumeAll.from_dict(kw)
    obj.validate()
    return _msg.encode(TOPIC_CIRCUIT_BREAKER_RESUME_ALL, obj.to_dict())


def make_circuit_breaker_resume_all_unchecked(
    *,
    gateway_id: str,
) -> list[bytes]:
    """Identical frames to ``make_circuit_breaker_resume_all``, without
    ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    return [
        _TOPIC_CIRCUIT_BREAKER_RESUME_ALL_BYTES,
        _msg.dumps(
            {
                "gateway_id": str(gateway_id),
            }
        ),
    ]


def parse_circuit_breaker_resume_all(frames: list[bytes]) -> "CircuitBreakerResumeAll":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    _topic, payload = _msg.decode(frames)
    obj = CircuitBreakerResumeAll.from_dict(payload)
    obj.validate()
    return obj


def describe_circuit_breaker_resume_all() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _CIRCUIT_BREAKER_RESUME_ALL_FIELDS


TOPIC_CIRCUIT_BREAKER_RESUME_ALL_ACK = (
    "risk.circuit_breaker_resume_all_ack.{gateway_id}"
)
PREFIX_CIRCUIT_BREAKER_RESUME_ALL_ACK = "risk.circuit_breaker_resume_all_ack."
_CIRCUIT_BREAKER_RESUME_ALL_ACK_RE = re.compile(
    "risk\\.circuit_breaker_resume_all_ack\\.(?P<gateway_id>[^.]+)"
)


_CIRCUIT_BREAKER_RESUME_ALL_ACK_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "name": "gateway_id",
        "type": "string",
        "unit": None,
        "required": True,
        "doc": "",
        "constraints": {"max_len": 32},
    },
    {
        "name": "accepted",
        "type": "bool",
        "unit": None,
        "required": True,
        "doc": "",
    },
    {
        "name": "reason",
        "type": "string",
        "unit": None,
        "required": False,
        "doc": "",
        "constraints": {"max_len": 512},
    },
    {
        "name": "resumed_symbols",
        "type": "int",
        "unit": "dimensionless",
        "required": False,
        "doc": "",
        "constraints": {"ge": 0},
    },
    {
        "name": "resumed_symbol_ids",
        "type": "list",
        "unit": None,
        "required": False,
        "doc": "AR-0.5: the symbols counted in resumed_symbols, by name.",
    },
)


@dataclass(frozen=True, slots=True)
class CircuitBreakerResumeAllAck:
    """Engine to ADMIN: how many symbols came back.

    No cancelled_quotes counterpart: resuming pulls nothing. The halt ack and the resume
    ack are deliberately different shapes because they report different things, not one
    shape with a field left at zero.
    """

    gateway_id: str
    accepted: bool
    reason: str = ""
    resumed_symbols: int = 0  # unit: dimensionless
    resumed_symbol_ids: list[str] = field(default_factory=list)

    def validate(self) -> None:
        """Raise MessageValidationError if any declared rule fails.

        The only strictness gate: ``from_dict`` coerces but never validates, so a reader
        of historical data can opt out of the rules by calling ``from_dict`` alone
        (design section 5.1.1).
        """
        if len(self.gateway_id) > 32:
            raise MessageValidationError(
                f"gateway_id: length {len(self.gateway_id)} exceeds max_len 32"
            )
        if len(self.reason) > 512:
            raise MessageValidationError(
                f"reason: length {len(self.reason)} exceeds max_len 512"
            )
        if self.resumed_symbols < 0:
            raise MessageValidationError(
                f"resumed_symbols: {self.resumed_symbols!r} must be >= 0"
            )

    @classmethod
    def from_dict(cls, p: Mapping[str, Any]) -> "CircuitBreakerResumeAllAck":
        """Coerce a payload mapping into this message. Does NOT validate.

        Mirrors the hand-written payload's coercion exactly, including its lenient
        fallbacks, so it is a drop-in replacement for readers of already-published data
        (design section 5.1.1).
        """
        return cls(
            gateway_id=str(p.get("gateway_id", "")),
            accepted=bool(p["accepted"]),
            reason=str(p.get("reason", "")),
            resumed_symbols=int(p.get("resumed_symbols", 0)),
            resumed_symbol_ids=[str(item) for item in p.get("resumed_symbol_ids", [])],
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the bus payload, in the spec's declared field order."""
        return {
            "accepted": self.accepted,
            "reason": self.reason,
            "resumed_symbols": self.resumed_symbols,
            "resumed_symbol_ids": self.resumed_symbol_ids,
        }


def topic_circuit_breaker_resume_all_ack(gateway_id: str) -> str:
    """Build this message's topic without a string literal."""
    return f"risk.circuit_breaker_resume_all_ack.{gateway_id}"


def match_circuit_breaker_resume_all_ack(topic: str) -> str | None:
    """Return ``gateway_id`` when ``topic`` matches, else None."""
    m = _CIRCUIT_BREAKER_RESUME_ALL_ACK_RE.fullmatch(topic)
    return m.group("gateway_id") if m else None


def make_circuit_breaker_resume_all_ack(**kw: Any) -> list[bytes]:
    """Coerce, validate, and return the TWO bus frames [topic, payload].

    The per-topic sequence third frame is NOT added here; it is appended by
    SequencedPublisher.send_multipart() at publish time (edumatcher/messaging/bus.py).

    Routes through ``from_dict`` rather than the dataclass constructor, so a caller
    passing ``price=100`` puts a float on the wire rather than an int (design section
    5.1.1).
    """
    obj = CircuitBreakerResumeAllAck.from_dict(kw)
    obj.validate()
    return _msg.encode(
        topic_circuit_breaker_resume_all_ack(obj.gateway_id), obj.to_dict()
    )


def make_circuit_breaker_resume_all_ack_unchecked(
    *,
    gateway_id: str,
    accepted: bool,
    reason: str = "",
    resumed_symbols: int = 0,
    resumed_symbol_ids: list[str] = [],
) -> list[bytes]:
    """Identical frames to ``make_circuit_breaker_resume_all_ack``, without
    ``validate()``.

    For measured hot paths only; every other caller should use the validating
    constructor. Builds the payload directly rather than via the dataclass, which is
    what makes it cheap enough to be worth having — see the generator's _unchecked_block
    docstring for the measurements.

    Coerces exactly as ``make_*`` does, so for any input the two emit byte-identical
    frames.
    """
    return [
        topic_circuit_breaker_resume_all_ack(gateway_id).encode(),
        _msg.dumps(
            {
                "accepted": bool(accepted),
                "reason": str(reason),
                "resumed_symbols": int(resumed_symbols),
                "resumed_symbol_ids": [str(item) for item in resumed_symbol_ids],
            }
        ),
    ]


def parse_circuit_breaker_resume_all_ack(
    frames: list[bytes],
) -> "CircuitBreakerResumeAllAck":
    """Decode bus frames into a validated message.

    Raises MessageValidationError if the payload breaks a declared rule. Call
    ``from_dict`` on a decoded payload instead to read without validating.
    """
    topic, payload = _msg.decode(frames)
    matched = match_circuit_breaker_resume_all_ack(topic)
    if matched is None:
        raise MessageValidationError(
            f"topic {topic!r} is not {TOPIC_CIRCUIT_BREAKER_RESUME_ALL_ACK!r}"
        )
    payload = {**payload, "gateway_id": matched}
    obj = CircuitBreakerResumeAllAck.from_dict(payload)
    obj.validate()
    return obj


def describe_circuit_breaker_resume_all_ack() -> tuple[dict[str, Any], ...]:
    """Return field metadata, for spy tools and runtime pretty-printing."""
    return _CIRCUIT_BREAKER_RESUME_ALL_ACK_FIELDS


FAMILY_TOPICS: tuple[str, ...] = (
    TOPIC_KILL_SWITCH,
    TOPIC_KILL_SWITCH_ACK,
    TOPIC_KILL_SWITCH_GATEWAY,
    TOPIC_KILL_SWITCH_GATEWAY_ACK,
    TOPIC_GATEWAY_KICK,
    TOPIC_GATEWAY_KICK_ACK,
    TOPIC_KILL_SWITCH_GLOBAL,
    TOPIC_KILL_SWITCH_GLOBAL_ACK,
    TOPIC_BAND,
    TOPIC_SYMBOL_HALT,
    TOPIC_SYMBOL_HALT_ACK,
    TOPIC_SYMBOL_RESUME,
    TOPIC_SYMBOL_RESUME_ACK,
    TOPIC_CANCEL_SYMBOL,
    TOPIC_CANCEL_SYMBOL_ACK,
    TOPIC_FORCE_UNCROSS,
    TOPIC_FORCE_UNCROSS_ACK,
    TOPIC_CIRCUIT_BREAKER_HALT_ALL,
    TOPIC_CIRCUIT_BREAKER_HALT_ALL_ACK,
    TOPIC_CIRCUIT_BREAKER_RESUME_ALL,
    TOPIC_CIRCUIT_BREAKER_RESUME_ALL_ACK,
)
