"""The scenario sessions' engine configuration (AG27).

Three symbols (AAA and CCC at two decimals, BBB at four), two market makers,
six noise traders that make the background, three scenario actors and an
instructor. Circuit breakers are on (the breaker-gaming scenario trips one), with the
reopening call's random end seeded so a recording repeats; collars are off,
so an aggressive order is never refused for its price.

``simulation: true`` is the marker every scenario run checks for
(:mod:`.marker`): a configuration without it is refused.
"""

from __future__ import annotations

MARKET_MAKERS = ("MM01", "MM02")
NOISE = ("N01", "N02", "N03", "N04", "N05", "N06")
ACTORS = ("S01", "S02", "S03")
INSTRUCTOR = "OPS01"
GATEWAYS = (*MARKET_MAKERS, *NOISE, *ACTORS, INSTRUCTOR)

#: Reference prices, in ticks.
REFERENCE = {"AAA": 10000, "BBB": 25000, "CCC": 5000}


def _participants() -> str:
    rows = []
    for gw in MARKET_MAKERS:
        rows.append(f"- id: {gw}\n  role: MARKET_MAKER\n  disconnect_behaviour: CANCEL_QUOTES_ONLY\n  quote_refresh_policy: NEVER_INACTIVATE\n  smp_action: CANCEL_AGGRESSOR\n")  # fmt: skip
    for gw in (*NOISE, *ACTORS):
        rows.append(f"- id: {gw}\n  role: TRADER\n  disconnect_behaviour: CANCEL_ALL\n  smp_action: CANCEL_AGGRESSOR\n")  # fmt: skip
    rows.append(
        f"- id: {INSTRUCTOR}\n  role: ADMIN\n  disconnect_behaviour: LEAVE_ALL\n"
    )
    return "".join(rows)


CONFIG_YAML = f"""\
simulation: true
sessions_enabled: true
locale:
  session_timezone: Europe/Stockholm
enforce_collars: false
enforce_circuit_breakers: true
require_mm_seed_quotes: false
circuit_breaker_defaults:
  reference_window_ns: 300000000000
  reopening:
    random_seed: 2026
  levels:
    L1:
      price_shift_pct: 0.05
      halt_duration_ns: 60000000000
participants:
{_participants()}symbols:
  AAA:
    tick_decimals: 2
    last_buy_price: 100.0
    last_sell_price: 100.0
  BBB:
    tick_decimals: 4
    last_buy_price: 2.5
    last_sell_price: 2.5
  CCC:
    tick_decimals: 2
    last_buy_price: 50.0
    last_sell_price: 50.0
"""
