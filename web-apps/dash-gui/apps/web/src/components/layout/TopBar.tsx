/**
 * Top bar (design §12.2): the shared bar with the exchange status as its
 * context and the time range and refresh pickers as its tools.
 */

import clsx from "clsx";
import { AppBar } from "../../shell/AppBar.js";
import type { ConnectionBadgeState } from "../../shell/ConnectionBadge.js";
import { HelpButton } from "../../shell/HelpButton.js";
import { SessionIndicator } from "../../shell/SessionIndicator.js";
import { HELP_TOPICS } from "../help/helpContent.js";
import { DashSettings } from "../shared/DashSettings.js";
import { RefreshPicker, TimePicker } from "./TimePicker.js";
import { EXCHANGE_STATUS, UNKNOWN_STATUS } from "../../lib/status.js";
import { useDashStore, type SocketState } from "../../store/useDashStore.js";
import appVersion from "../../version.json";

/** The bridge connection only; pm-monitor's own state is the banner's. */
const SOCKET: Record<SocketState, ConnectionBadgeState> = {
  OPEN: "live",
  CONNECTING: "connecting",
  CLOSED: "offline",
};

function ExchangeStatusPill() {
  const status = useDashStore((s) => s.snapshot?.exchange.status);
  const look = status ? EXCHANGE_STATUS[status] : UNKNOWN_STATUS;
  return (
    <span
      role="status"
      aria-label={`Exchange status ${look.label}`}
      className={clsx("flex items-center gap-1.5 rounded border px-2 py-0.5 text-xs font-semibold tracking-wider", look.text, look.border)}
    >
      <span aria-hidden="true">{look.glyph}</span>
      {look.label}
    </span>
  );
}

/** The session phase from pm-md-gwy; pm-monitor's trading date goes in the tooltip. */
function SessionBadge() {
  const session = useDashStore((s) => s.session);
  const tz = useDashStore((s) => s.sessionTz);
  const tradingDate = useDashStore((s) => s.snapshot?.exchange.trading_date);
  return (
    <span data-testid="session-badge" title={tradingDate ? `Trading date ${tradingDate} (${tz})` : tz}>
      <SessionIndicator
        state={session?.state ?? null}
        nextState={session?.nextState ?? null}
        nextAt={session?.nextAt ?? null}
        timeZone={tz}
      />
    </span>
  );
}

export function TopBar() {
  const socket = useDashStore((s) => s.socket);

  return (
    <AppBar
      app="pm-dash-ui"
      version={appVersion.version}
      context={<ExchangeStatusPill />}
      session={<SessionBadge />}
      tools={
        <>
          <TimePicker />
          <RefreshPicker />
        </>
      }
      settings={<DashSettings />}
      help={<HelpButton topics={HELP_TOPICS} />}
      connection={{ state: SOCKET[socket], detail: "pm-dash-bridge" }}
    />
  );
}
