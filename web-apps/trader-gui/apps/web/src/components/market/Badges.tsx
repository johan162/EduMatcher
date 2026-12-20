import { Star } from "lucide-react";
import { formatPrice } from "@/lib/formatters.js";

/** The levels the engine gives an operator's halt (one symbol, or the whole market). */
const ADMIN_LEVELS: Record<string, string> = {
  ADMIN_SYMBOL: "Administrative halt",
  ADMIN_ALL: "Administrative halt of the whole market",
};

/**
 * Circuit-breaker halt badge (§10.4).
 * `level` is a circuit-breaker level name ("L2"), or for an operator's halt
 * the engine's `ADMIN_SYMBOL` / `ADMIN_ALL` (null when not known): those
 * read as a bare HALT, never as the engine's code or "Level null".
 */
/** A halt's circuit-breaker level, or null for an operator's halt (which has none). */
export function haltLevel(level: string | null | undefined): string | null {
  return level && !(level in ADMIN_LEVELS) ? level : null;
}

export function HaltBadge({ level }: { level: string | null }) {
  const admin = haltLevel(level) === null;
  return (
    <span
      className="inline-flex items-center px-1.5 py-0.5 rounded bg-halt text-black text-[10px] font-medium"
      title={admin ? (ADMIN_LEVELS[level ?? ""] ?? "Administrative halt") : `Circuit breaker level ${level}`}
    >
      {admin ? "HALT" : `HALT ${level}`}
    </span>
  );
}

/**
 * Auction badge with the indicative equilibrium price when the engine has
 * one. `eqPrice` is legitimately null while the book would not cross — an
 * informative reading (§6.10), not a missing value, so it renders as an
 * explicit "no cross" rather than being hidden.
 */
export function AuctionBadge({
  eqPrice,
  indicative,
  tickDecimals,
}: {
  eqPrice: number | null;
  indicative: boolean;
  tickDecimals: number;
}) {
  return (
    <span
      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-auction text-black text-[10px] font-medium"
      title={indicative ? "Indicative uncross — auction still in its call phase" : "Final uncross"}
    >
      AUCTION
      <span className="price-cell">
        {eqPrice === null ? "no cross" : formatPrice(eqPrice, tickDecimals)}
      </span>
      {indicative && <span className="opacity-70">~</span>}
    </span>
  );
}

/** Watchlist star toggle (§20.4). */
export function WatchStar({
  symbol,
  watched,
  onToggle,
}: {
  symbol: string;
  watched: boolean;
  onToggle: (symbol: string) => void;
}) {
  return (
    <button
      type="button"
      // The row itself selects the symbol; the star must not do both.
      onClick={(e) => {
        e.stopPropagation();
        onToggle(symbol);
      }}
      aria-pressed={watched}
      aria-label={watched ? `Remove ${symbol} from watchlist` : `Add ${symbol} to watchlist`}
      className={watched ? "text-amber-400" : "text-fg-faint hover:text-fg-dim"}
    >
      <Star size={12} fill={watched ? "currentColor" : "none"} />
    </button>
  );
}

/** Signed change-% cell, coloured by direction (§10.2 ChangeCell). */
export function ChangeCell({ pct }: { pct: number | null }) {
  if (pct === null) return <span className="price-cell text-fg-faint">—</span>;
  const cls = pct > 0 ? "text-up" : pct < 0 ? "text-down" : "text-fg-dim";
  return (
    <span className={`price-cell ${cls}`}>
      {pct > 0 ? "+" : ""}
      {pct.toFixed(2)}%
    </span>
  );
}
