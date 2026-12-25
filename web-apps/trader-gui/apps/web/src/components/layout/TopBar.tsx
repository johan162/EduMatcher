import { Bell, Search } from "lucide-react";
import { TraderSettings } from "@/components/shared/TraderSettings.js";
import { useConnectionHealth } from "@/hooks/useConnectionHealth.js";
import { formatClock } from "@/lib/formatters.js";
import { AppBar } from "@/shell/AppBar.js";
import type { ConnectionBadgeState } from "@/shell/ConnectionBadge.js";
import { HelpToggle } from "@/shell/HelpButton.js";
import { SessionIndicator } from "@/shell/SessionIndicator.js";
import { useAuthStore } from "@/store/useAuthStore.js";
import { useNotificationStore } from "@/store/useNotificationStore.js";
import { useSessionStore } from "@/store/useSessionStore.js";
import { useUiStore } from "@/store/useUiStore.js";
import appVersion from "../../version.json";

const HEALTH_BADGE: Record<"connected" | "reconnecting" | "disconnected", ConnectionBadgeState> = {
  connected: "live",
  reconnecting: "reconnecting",
  disconnected: "offline",
};

function TraderSession() {
  const { phase, phaseSince, timezone, countdownTarget } = useSessionStore();
  const target = countdownTarget(Date.now());
  return (
    <SessionIndicator
      // The store's default phase is not a reading: unknown until one has arrived.
      state={phaseSince === null ? null : phase}
      nextState={target?.toState ?? null}
      nextAt={target ? new Date(target.at).toISOString() : null}
      since={phaseSince}
      timeZone={timezone ?? "UTC"}
    />
  );
}

export function TopBar() {
  const role = useAuthStore((s) => s.role);
  const gatewayId = useAuthStore((s) => s.gatewayId);
  const logout = useAuthStore((s) => s.logout);
  const unread = useNotificationStore((s) => s.unread);
  const toggleEventCenter = useUiStore((s) => s.toggleEventCenter);
  const helpOpen = useUiStore((s) => s.helpOpen);
  const toggleHelp = useUiStore((s) => s.toggleHelp);
  const toggleCommandPalette = useUiStore((s) => s.toggleCommandPalette);
  const health = useConnectionHealth();
  const updated = health.lastMarketDataAt === null ? "none yet" : formatClock(health.lastMarketDataAt);

  return (
    <AppBar
      app="pm-trading-ui"
      version={appVersion.version}
      session={<TraderSession />}
      tools={
        <>
          <button
            type="button"
            className="ms-icon"
            onClick={toggleCommandPalette}
            aria-label="Command palette"
            title="Search (Ctrl+K)"
          >
            <Search size={16} />
          </button>
          <button
            type="button"
            className="ms-icon"
            onClick={toggleEventCenter}
            aria-label={`Notifications (${unread} unread)`}
            title="Notifications (Ctrl+.)"
          >
            <Bell size={16} />
            {unread > 0 && <span className="ms-count">{unread > 99 ? "99+" : unread}</span>}
          </button>
        </>
      }
      settings={<TraderSettings />}
      help={<HelpToggle open={helpOpen} onClick={toggleHelp} />}
      connection={{
        state: HEALTH_BADGE[health.overall],
        detail: "pm-api-gwy",
        title: `events: ${health.events} · market-data: ${health.marketData}${
          health.adminMonitor ? ` · monitor: ${health.adminMonitor}` : ""
        } · last update: ${updated}`,
      }}
      identity={{ id: gatewayId, role, onLogout: logout }}
    />
  );
}
