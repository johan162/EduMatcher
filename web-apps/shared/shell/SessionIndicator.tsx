/**
 * The exchange session in the top bar: the phase, the next phase with the
 * time left to it, and the exchange clock.
 *
 *     [Continuous]  → Closing Auction in 03:08  12:51:37
 *
 * The countdown is shown only while a future transition is known: a manually
 * driven session has none, and a countdown to zero would announce a
 * transition that is not coming. The time spent in the phase replaces it
 * where the application knows when the phase began.
 */

import { useEffect, useState } from "react";

const PHASES: Record<string, { label: string; badge: string }> = {
  PRE_OPEN: { label: "Pre-Open", badge: "bg-slate-500 text-white" },
  OPENING_AUCTION: { label: "Opening Auction", badge: "bg-amber-500 text-black" },
  CONTINUOUS: { label: "Continuous", badge: "bg-emerald-500 text-black" },
  CLOSING_AUCTION: { label: "Closing Auction", badge: "bg-amber-500 text-black" },
  CLOSED: { label: "Closed", badge: "bg-red-600 text-white" },
};
const UNKNOWN = { label: "Unknown", badge: "bg-zinc-600 text-white" };

export function phaseMeta(state: string | null | undefined): { label: string; badge: string } {
  return (state && PHASES[state]) || UNKNOWN;
}

/** `MM:SS`, or `HH:MM:SS` from one hour. */
export function formatCountdown(remainingMs: number): string {
  if (remainingMs <= 0) return "00:00";
  const totalSec = Math.floor(remainingMs / 1000);
  const h = Math.floor(totalSec / 3600);
  const mm = String(Math.floor((totalSec % 3600) / 60)).padStart(2, "0");
  const ss = String(totalSec % 60).padStart(2, "0");
  return h > 0 ? `${String(h).padStart(2, "0")}:${mm}:${ss}` : `${mm}:${ss}`;
}

function clock(now: number, timeZone: string): string {
  const options = { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" } as const;
  try {
    return new Intl.DateTimeFormat("en-GB", { ...options, timeZone }).format(now);
  } catch {
    // A zone this browser does not know must not take the page down.
    return `${new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" }).format(now)} UTC`;
  }
}

/** Unix ms, re-read on every whole second. */
function useSecondClock(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    let interval: ReturnType<typeof setInterval> | undefined;
    const align = setTimeout(
      () => {
        setNow(Date.now());
        interval = setInterval(() => setNow(Date.now()), 1000);
      },
      1000 - (Date.now() % 1000),
    );
    return () => {
      clearTimeout(align);
      if (interval !== undefined) clearInterval(interval);
    };
  }, []);
  return now;
}

export interface SessionIndicatorProps {
  /** Engine session state (`CONTINUOUS`, …); null or `UNKNOWN` until known. */
  state: string | null;
  nextState: string | null;
  /** ISO-8601 time of the next transition. */
  nextAt: string | null;
  /** When the phase began, Unix ms, if the application knows it. */
  since?: number | null;
  /** IANA exchange session timezone for the clock. */
  timeZone: string;
}

export function SessionIndicator({ state, nextState, nextAt, since, timeZone }: SessionIndicatorProps) {
  const now = useSecondClock();
  const meta = phaseMeta(state);
  const known = meta !== UNKNOWN;
  const target = nextAt ? Date.parse(nextAt) : NaN;
  const countdown = known && nextState && target > now ? target - now : null;

  return (
    <span className="ms-session" data-testid="session-indicator">
      <span className={`ms-phase ${meta.badge}`} aria-label="session phase">
        {meta.label}
      </span>
      {countdown !== null ? (
        <span className="ms-next ms-drop-2">
          <span className="ms-dim">→</span>
          <span className="ms-dim">{phaseMeta(nextState).label}</span>
          <span className="ms-mono" aria-label="time to next session phase">
            in {formatCountdown(countdown)}
          </span>
        </span>
      ) : known && since ? (
        <span className="ms-mono ms-dim ms-drop-2" aria-label="time elapsed in phase">
          {formatCountdown(now - since)} elapsed
        </span>
      ) : null}
      <span className="ms-mono ms-dim ms-drop-1" aria-label="exchange clock" title={timeZone}>
        {clock(now, timeZone)}
      </span>
    </span>
  );
}
