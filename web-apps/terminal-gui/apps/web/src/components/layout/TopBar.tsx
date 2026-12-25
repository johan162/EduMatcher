/**
 * Top bar (design §7.1, §7.2): app name, the session indicator and the global
 * connection indicator on the first row, the full row of view tabs below it.
 *
 * Tabs live here rather than in a left nav rail, which is where log-gui puts
 * them. Design §7.2 argues the case explicitly — six destinations (seven with
 * News) fit one row, and a terminal wants its horizontal space for data, not
 * chrome.
 */

import clsx from "clsx";
import { Gauge } from "lucide-react";
import { NavLink } from "react-router-dom";
import { AppBar } from "../../shell/AppBar.js";
import type { ConnectionBadgeState } from "../../shell/ConnectionBadge.js";
import { HelpButton } from "../../shell/HelpButton.js";
import { SessionIndicator } from "../../shell/SessionIndicator.js";
import { HELP_TOPICS } from "../help/helpContent.js";
import { useLiveStore, type ConnectionState } from "../../store/useLiveStore.js";
import { DENSITY_LABEL, usePrefsStore } from "../../store/usePrefsStore.js";
import appVersion from "../../version.json";

const VIEWS = [
  { to: "/", label: "Overview", end: true },
  { to: "/symbol", label: "Symbol", end: false },
  { to: "/index", label: "Index", end: false },
  { to: "/tape", label: "Tape", end: false },
  { to: "/movers", label: "Movers", end: false },
  { to: "/session", label: "Session", end: false },
  { to: "/news", label: "News", end: false },
] as const;

const CONNECTION: Record<ConnectionState, ConnectionBadgeState> = {
  LIVE: "live",
  RECONNECTING: "reconnecting",
  OFFLINE: "offline",
};

export function TopBar() {
  const connection = useLiveStore((s) => s.connectionState());
  const gateway = useLiveStore((s) => s.gateway);
  const sessionPhase = useLiveStore((s) => s.sessionPhase);
  const nextPhase = useLiveStore((s) => s.sessionNextPhase);
  const nextAt = useLiveStore((s) => s.sessionNextAt);
  const sessionTimezone = useLiveStore((s) => s.sessionTimezone);
  const density = usePrefsStore((s) => s.density);
  const cycleDensity = usePrefsStore((s) => s.cycleDensity);

  return (
    <>
      <AppBar
        app="pm-terminal-ui"
        version={appVersion.version}
        session={
          // A phase from a feed that is not live is stale: shown as Unknown.
          <SessionIndicator
            state={connection === "LIVE" ? sessionPhase : null}
            nextState={nextPhase}
            nextAt={nextAt}
            timeZone={sessionTimezone}
          />
        }
        tools={
          <button
            type="button"
            className="ms-tool"
            onClick={cycleDensity}
            title={`Density: ${DENSITY_LABEL[density]}. Click to change.`}
            aria-label={`Density: ${DENSITY_LABEL[density]}`}
          >
            <Gauge size={14} />
            <span className="ms-drop-3">{DENSITY_LABEL[density]}</span>
          </button>
        }
        help={<HelpButton topics={HELP_TOPICS} />}
        connection={{ state: CONNECTION[connection], detail: gateway ?? undefined }}
      />
      <nav className="flex h-10 shrink-0 items-center gap-1 border-b border-border bg-bg-subtle px-4">
        {VIEWS.map(({ to, label: viewLabel, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              clsx(
                "rounded px-3 py-1.5 text-xs font-semibold uppercase tracking-wider transition-colors",
                isActive ? "bg-accent text-accent-fg" : "text-fg-subtle hover:bg-bg-inset hover:text-fg",
              )
            }
          >
            {viewLabel}
          </NavLink>
        ))}
      </nav>
    </>
  );
}
