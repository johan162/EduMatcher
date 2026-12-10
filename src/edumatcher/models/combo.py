"""
Domain models: ComboOrder, ComboLeg, and related enums.

A combo order bundles two or more child orders (legs) across different symbols.
The engine decomposes the combo into child orders posted to per-symbol books.
The parent combo tracks whether all legs have filled.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from edumatcher.models.clock import now_ns
from edumatcher.models.ids import new_order_id

from edumatcher.models.order import (
    OrderStatus,
    OrderType,
    Side,
    SmpAction,
    TIF,
)


class ComboType(str, Enum):
    """Combo execution semantics."""

    AON = "AON"  # all-or-none: combo completes only when ALL legs are fully filled


class ComboStatus(str, Enum):
    """Combo-level lifecycle status."""

    PENDING = "PENDING"  # child orders posted, waiting for fills
    PARTIALLY_MATCHED = "PARTIALLY_MATCHED"  # 1+ legs filled, others still resting
    MATCHED = "MATCHED"  # all legs fully filled
    FAILED = "FAILED"  # a leg cancelled/expired; siblings cascade-cancelled
    CANCELLED = "CANCELLED"  # user cancelled the combo
    REJECTED = "REJECTED"  # combo rejected at entry (validation failure)


@dataclass
class ComboLeg:
    """One leg of a combo order."""

    symbol: str
    side: Side
    order_type: OrderType
    quantity: int
    # Per leg, not per combo: a combo's legs trade different instruments, and
    # two instruments need not share a tick scale. That is the whole reason
    # ComboLeg is a separate record from OcoLeg, whose legs share one symbol.
    tick_decimals: int = 0
    price_ticks: Optional[int] = None
    stop_price_ticks: Optional[int] = None
    # None means "not specified" (client/config omitted smp_action), distinct
    # from an explicit NONE. See SmpAction's docstring in models/order.py —
    # the engine resolves this to a concrete value (gateway default, else
    # SmpAction.NONE) before building the leg's child Order.
    smp_action: Optional[SmpAction] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "side": self.side.value,
            "order_type": self.order_type.value,
            "quantity": self.quantity,
            "tick_decimals": self.tick_decimals,
            "price_ticks": self.price_ticks,
            "stop_price_ticks": self.stop_price_ticks,
            "smp_action": (
                self.smp_action.value if self.smp_action is not None else None
            ),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ComboLeg":
        # The engine decodes order.combo legs here: a float tick count or
        # quantity must be refused, not rested (see Order.from_dict).
        for name in ("quantity", "tick_decimals", "price_ticks", "stop_price_ticks"):
            value = d.get(name)
            if value is not None and type(value) is not int:
                raise ValueError(f"{name} must be an integer, not {value!r}")
        _smp_raw = d.get("smp_action")
        return cls(
            symbol=d["symbol"],
            side=Side(d["side"]),
            order_type=OrderType(d["order_type"]),
            quantity=d["quantity"],
            tick_decimals=d.get("tick_decimals", 0),
            price_ticks=d.get("price_ticks"),
            stop_price_ticks=d.get("stop_price_ticks"),
            smp_action=SmpAction(_smp_raw) if _smp_raw is not None else None,
        )


@dataclass
class ComboOrder:
    """
    Parent combo order that owns one or more child orders (legs).

    The engine creates one child ``Order`` per leg and posts it to the
    per-symbol book.  This object tracks the aggregate status.
    """

    id: str  # internal UUID
    combo_id: str  # user-provided tracking label
    gateway_id: str
    combo_type: ComboType
    tif: TIF
    legs: list[ComboLeg]
    timestamp: int
    status: ComboStatus = ComboStatus.PENDING
    client_tag: str | None = None

    # Populated by the engine after child orders are created
    child_order_ids: list[str] = field(default_factory=list)
    leg_fill_qty: dict[int, int] = field(
        default_factory=dict
    )  # leg_index → qty filled so far
    leg_statuses: dict[int, str] = field(
        default_factory=dict
    )  # leg_index → OrderStatus.value

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    @property
    def is_fully_filled(self) -> bool:
        """True when every leg has status FILLED."""
        if len(self.leg_statuses) != len(self.legs):
            return False
        return all(s == OrderStatus.FILLED.value for s in self.leg_statuses.values())

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------
    @classmethod
    def create(
        cls,
        combo_id: str,
        gateway_id: str,
        combo_type: ComboType,
        tif: TIF,
        legs: list[ComboLeg],
        client_tag: str | None = None,
    ) -> "ComboOrder":
        return cls(
            id=new_order_id(),
            combo_id=combo_id,
            gateway_id=gateway_id,
            combo_type=combo_type,
            tif=tif,
            legs=legs,
            timestamp=now_ns(),
            client_tag=client_tag,
        )

    # ------------------------------------------------------------------
    # Serialization helpers
    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        """The full aggregate state, for persistence.

        Not a wire shape: ``order.combo`` uses ``to_submission_dict`` and
        ``combo.ack`` carries three scalars. ``save_gtc_combos`` is the only
        caller, and ``from_dict`` its only counterpart.
        """
        return {
            "id": self.id,
            "combo_id": self.combo_id,
            "gateway_id": self.gateway_id,
            "combo_type": self.combo_type.value,
            "tif": self.tif.value,
            "legs": [leg.to_dict() for leg in self.legs],
            "timestamp": self.timestamp,
            "status": self.status.value,
            "client_tag": self.client_tag,
            # A copy: the checkpoint writer serialises this on its own thread.
            "child_order_ids": list(self.child_order_ids),
            "leg_fill_qty": {str(k): v for k, v in self.leg_fill_qty.items()},
            "leg_statuses": {str(k): v for k, v in self.leg_statuses.items()},
        }

    def to_submission_dict(self) -> dict[str, Any]:
        """The ``order.combo`` wire shape: what a client can actually say.

        ``to_dict`` serialises the engine's aggregate *state* — ``id``,
        ``status``, ``child_order_ids``, ``leg_fill_qty``, ``leg_statuses`` —
        and was being reused as the submission format. A submitter fills none
        of those in: the lists and maps are always empty and the status is
        always PENDING, so they were noise on the wire that only the engine
        could ever populate.

        Separating them also removes the last map from any wire, which is what
        makes ``order.combo`` describable in the message generator's IDL once
        ``nested`` and ``list[T]`` land (design section 15.4).
        """
        payload = {
            "combo_id": self.combo_id,
            "gateway_id": self.gateway_id,
            "combo_type": self.combo_type.value,
            "tif": self.tif.value,
            "legs": [leg.to_dict() for leg in self.legs],
        }
        if self.client_tag is not None:
            payload["client_tag"] = self.client_tag
        return payload

    @classmethod
    def from_submission_dict(cls, d: dict[str, Any]) -> "ComboOrder":
        """Build a combo from a client submission.

        ``id``, ``timestamp`` and ``status`` are assigned here rather than read
        from the payload: they are the engine's to own, and a client that could
        choose its own internal id could collide with an existing one.
        """
        return cls.create(
            combo_id=d["combo_id"],
            gateway_id=d["gateway_id"],
            combo_type=ComboType(d["combo_type"]),
            tif=TIF(d["tif"]),
            legs=[ComboLeg.from_dict(leg) for leg in d["legs"]],
            client_tag=d.get("client_tag"),
        )

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ComboOrder":
        combo = cls(
            id=d["id"],
            combo_id=d["combo_id"],
            gateway_id=d["gateway_id"],
            combo_type=ComboType(d["combo_type"]),
            tif=TIF(d["tif"]),
            legs=[ComboLeg.from_dict(leg) for leg in d["legs"]],
            timestamp=d["timestamp"],
            status=ComboStatus(d["status"]),
            client_tag=d.get("client_tag"),
            child_order_ids=d.get("child_order_ids", []),
        )
        combo.leg_fill_qty = {int(k): v for k, v in d.get("leg_fill_qty", {}).items()}
        combo.leg_statuses = {int(k): v for k, v in d.get("leg_statuses", {}).items()}
        return combo
