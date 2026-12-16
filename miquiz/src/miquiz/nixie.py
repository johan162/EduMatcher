"""Dashboard figures drawn as nixie tubes (design §13; *Settings → Look*).

A nixie tube is a glass envelope filled with neon. It holds a stack of ten
wire cathodes, one per numeral, behind a fine mesh anode; the cathode under
power is wrapped in an orange glow. The drawing follows that construction
from back to front: the glass, the unlit cathodes behind the lit one, the
glow in three layers, the unlit cathodes in front of it (real wires cross the
lit numeral too), the mesh, and the reflections on the glass.

Like the charts (``charts``), a figure is inline SVG built on the server, with
every colour in ``theme.css`` and no ``style=`` attribute (the CSP forbids
it). ``sprite`` holds the shared shapes and goes on the page once; ``display``
draws one figure from them. The picture is hidden from screen readers and
paper, which get the same figure as text.
"""

from __future__ import annotations

import re

from markupsafe import Markup, escape

# The numerals as bent wire, in a 24 x 40 box. Nine is the six turned round.
CATHODES = {
    "0": "M12 1C5.2 1 1.5 9 1.5 20S5.2 39 12 39 22.5 31 22.5 20 18.8 1 12 1Z",
    "1": "M6.5 8.5 13 1V39",
    "2": "M2.5 11.5C2.5 5 6.4 1 12 1S21.5 4.8 21.5 11C21.5 20.5 2.8 26.5 2 39H22",
    "3": "M3 1H21L11.2 15.5C18 15.5 22.3 20.3 22.3 27.2C22.3 34.5 17.7 39 11.5 39"
    "C6.5 39 3 36.6 1.5 32",
    "4": "M17 39V1L1.5 28H22.5",
    "5": "M20.5 1H5L3.5 17.8C6 15.5 8.7 14.6 11.7 14.6C18 14.6 22.3 19.4 22.3 26.7"
    "S17.9 39 11.5 39C6.8 39 3.3 36.8 1.5 32.5",
    "6": "M17.5 1C9 9 1.7 17.5 1.7 27C1.7 34.5 6 39 12 39S22.3 34.5 22.3 27.5"
    "S18 16 12 16C7 16 3.2 19 2.1 23.5",
    "7": "M2 1H22L9 39",
    "8": "M12 1C7 1 3.5 4.5 3.5 9.5S7 18 12 18 20.5 14.5 20.5 9.5 17 1 12 1Z"
    "M12 18C6 18 1.7 22.5 1.7 28.5S6 39 12 39 22.3 34.5 22.3 28.5 18 18 12 18Z",
    "9": "M6.5 39C15 31 22.3 22.5 22.3 13C22.3 5.5 18 1 12 1S1.7 5.5 1.7 12.5"
    "S6 24 12 24C17 24 20.8 21 21.9 16.5",
}
# Symbol tubes hold signs instead of numerals.
SYMBOLS = {
    "%": "M21 2 3 38M6.5 2.5A4.5 5.5 0 1 1 6.4 2.5ZM17.5 26.5A4.5 5.5 0 1 1 17.4 26.5Z",
    "–": "M3 20H21",
}
SYMBOL_IDS = {"%": "pc", "–": "minus"}

# From the front of the stack to the back.
STACK = "1643807259"

TUBE_W = 44
TUBE_H = 104
DOT_W = 9
GAP_W = 8
LETTER_W = 11  # an engraved unit ("min") beside the tubes
REM = 0.056  # rem per unit: a tube is about 2.5 rem wide and 5.8 rem high

_GLASS = "M3 92V23C3 10 11 5 19 4.2C20.4 4 21 2.4 22 .6C23 2.4 23.6 4 25 4.2C33 5 41 10 41 23V92Z"
_TOKENS = re.compile(r"[0-9]|[.,]|%|–|\s+|[^0-9.,%–\s]+")


def _glyph_id(char: str) -> str:
    return f"nx-{SYMBOL_IDS.get(char, char)}"


def sprite() -> Markup:
    """The shapes every tube is built from; once per page, draws nothing."""
    glyphs = "".join(
        f'<path id="{_glyph_id(c)}" d="{d}"/>' for c, d in (CATHODES | SYMBOLS).items()
    )
    return Markup(
        '<svg class="visually-hidden" width="0" height="0" aria-hidden="true"'
        ' focusable="false"><defs>'
        f"{glyphs}"
        # The glow: a wide halo in the gas and a tight sheath on the wire.
        '<filter id="nx-halo" x="-100%" y="-60%" width="300%" height="220%">'
        '<feGaussianBlur stdDeviation="4.5"/></filter>'
        '<filter id="nx-sheath" x="-50%" y="-30%" width="200%" height="160%">'
        '<feGaussianBlur stdDeviation="1.1"/></filter>'
        '<filter id="nx-soft" x="-100%" y="-30%" width="300%" height="160%">'
        '<feGaussianBlur stdDeviation=".9"/></filter>'
        # Curved glass: light at both edges, almost clear in the middle.
        '<linearGradient id="nx-glass"><stop class="nx-edge" offset="0"/>'
        '<stop class="nx-clear" offset=".22"/><stop class="nx-clear" offset=".8"/>'
        '<stop class="nx-edge" offset="1"/></linearGradient>'
        '<radialGradient id="nx-gas" cy=".5" r=".62"><stop class="nx-gas-in" offset="0"/>'
        '<stop class="nx-gas-out" offset="1"/></radialGradient>'
        '<linearGradient id="nx-base"><stop class="nx-base-dark" offset="0"/>'
        '<stop class="nx-base-light" offset=".3"/>'
        '<stop class="nx-base-dark" offset="1"/></linearGradient>'
        # The honeycomb of the mesh anode.
        '<pattern id="nx-mesh" width="4.4" height="7.6" patternUnits="userSpaceOnUse">'
        '<path class="nx-mesh-wire" d="M0 1.27 2.2 0 4.4 1.27V3.8L2.2 5.07 0 3.8Z'
        'M2.2 5.07V7.6"/></pattern>'
        # A tube without its cathodes, behind and in front of them.
        '<g id="nx-back">'
        f'<path class="nx-vacuum" d="{_GLASS}"/>'
        '<path class="nx-lead" d="M13 72V92M19 74V92M25 74V92M31 72V92"/>'
        '<path class="nx-frame" d="M7 25H37M7 75H37"/></g>'
        '<g id="nx-front">'
        '<rect class="nx-mesh" x="7" y="25" width="30" height="50" fill="url(#nx-mesh)"/>'
        f'<path class="nx-envelope" d="{_GLASS}" fill="url(#nx-glass)"/>'
        '<path class="nx-shine" d="M8.5 84V25C8.5 16 12 12 16 10.5"'
        ' filter="url(#nx-soft)"/>'
        '<path class="nx-glint" d="M37 80V30"/>'
        '<path class="nx-glint" d="M15 8.4C19 6.9 25 6.9 29 8.4"/>'
        '<rect x="1" y="88" width="42" height="15" rx="2.5" fill="url(#nx-base)"/>'
        '<path class="nx-ring" d="M1.6 90.6H42.4"/></g>'
        "</defs></svg>"
    )


def _wires(chars: str, css: str) -> str:
    uses = "".join(f'<use href="#{_glyph_id(c)}"/>' for c in chars)
    return f'<g class="{css}">{uses}</g>' if uses else ""


def _tube(char: str, x: int) -> str:
    ref = f'<use href="#{_glyph_id(char)}"'
    numeral = char in CATHODES
    stack = STACK if numeral else char
    depth = stack.index(char)
    # On load a numeral tube runs once through its whole stack, as nixie
    # clocks do to keep unused cathodes clean, and then settles.
    run = _wires(STACK, "nx-run") if numeral else ""
    return (
        f'<g class="nx-tube" transform="translate({x} 0)"><use href="#nx-back"/>'
        '<g transform="translate(9 28.5) scale(1.08)">'
        f'{_wires(stack[depth + 1:], "nx-unlit")}{run}'
        '<g class="nx-lit">'
        '<ellipse class="nx-gas" cx="12" cy="20" rx="17" ry="30" fill="url(#nx-gas)"/>'
        f'{ref} class="nx-halo" filter="url(#nx-halo)"/>'
        f'{ref} class="nx-sheath" filter="url(#nx-sheath)"/>'
        f'{ref} class="nx-core"/></g>'
        f'{_wires(stack[:depth], "nx-unlit nx-near")}'
        '</g><use href="#nx-front"/>'
        '<ellipse class="nx-spill" cx="22" cy="90" rx="17" ry="2.4"'
        ' filter="url(#nx-soft)"/></g>'
    )


def _dot(x: int) -> str:
    """The decimal point: a small neon lamp between two tubes."""
    at = f'cx="{x + DOT_W / 2:g}" cy="81"'
    return (
        f'<g class="nx-tube"><g class="nx-lit">'
        f'<circle class="nx-dot-halo" {at} r="5" filter="url(#nx-halo)"/>'
        f'<circle class="nx-dot" {at} r="2.3"/></g></g>'
    )


def display(value: object) -> Markup:
    """``value`` (``42``, ``"75.0 %"``, ``"25 min"``) as a row of tubes.

    Digits, ``%`` and the dash for "no value" get a tube each, a decimal
    point a small lamp; anything else is engraved beside the tubes.
    """
    text = str(value)
    parts: list[str] = []
    x = 0
    for token in _TOKENS.findall(text):
        if token in CATHODES or token in SYMBOLS:
            parts.append(_tube(token, x))
            x += TUBE_W
        elif token in ".,":
            parts.append(_dot(x))
            x += DOT_W
        elif token.isspace():
            x += GAP_W
        else:
            parts.append(
                f'<text class="nx-unit" x="{x}" y="72" font-size="20">{escape(token)}</text>'
            )
            x += LETTER_W * len(token)
    width = max(x, 1)
    return Markup(
        f'<svg class="nixie" viewBox="0 0 {width} {TUBE_H}" width="{width * REM:.2f}rem"'
        f' aria-hidden="true" focusable="false">{"".join(parts)}</svg>'
    ) + Markup('<span class="visually-hidden nixie-text">{}</span>').format(text)
