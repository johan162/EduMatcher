/** Top bar (design §7.2): the shared bar with the unacknowledged count as its context. */

import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AppBar } from "../../shell/AppBar.js";
import type { ConnectionBadgeState } from "../../shell/ConnectionBadge.js";
import { HelpButton } from "../../shell/HelpButton.js";
import { HELP_TOPICS } from "../help/helpContent.js";
import { SessionIndicator } from "../../shell/SessionIndicator.js";
import { api } from "../../lib/api.js";
import { useUiConfig } from "../../lib/useUiConfig.js";
import type { LogLevel } from "@edumatcher/log-types";
import { useLiveStore, type SourceState } from "../../store/useLiveStore.js";
import appVersion from "../../version.json";

/** What the unacked count covers at each ISSUES_ALERT_LEVEL ("and above"). */
const ALERT_LEVEL_NOUN: Record<LogLevel, string> = {
  DEBUG: "issues",
  INFO: "issues",
  WARNING: "warnings+errors",
  ERROR: "errors",
  CRITICAL: "critical",
};

const STATE_BADGE:Record<SourceState, { state: ConnectionBadgeState; cause: string }> = {
  LIVE: { state: "live", cause: "" },
  RECONNECTING: { state: "reconnecting", cause: "" },
  LOG_SERVER_DOWN: { state: "offline", cause: "log server down" },
  HISTORY_UNAVAILABLE: { state: "offline", cause: "log.db unavailable" },
};

export function TopBar() {
  const connectionState = useLiveStore((s) => s.connectionState());
  const serverName = useLiveStore((s) => s.serverState?.server ?? "log-srv");
  const session = useLiveStore((s) => s.marketSession);

  const uiConfig = useUiConfig();
  const alertLevel = uiConfig?.alertLevel;
  const { data: unackedIssues } = useQuery({
    queryKey: ["issues", { acked: false, minLevel: alertLevel }],
    queryFn: () => api.issues({ acked: false, minLevel: alertLevel }),
    // Waits for the configured level rather than guessing ERROR: a badge
    // computed from the wrong threshold is worse than a badge one tick late.
    enabled: alertLevel !== undefined,
    refetchInterval: 15_000,
  });
  const unackedCount = unackedIssues?.issues.length ?? 0;

  const badge = STATE_BADGE[connectionState];

  return (
    <AppBar
      app="pm-log-ui"
      version={appVersion.version}
      context={
        <Link
          to="/alerts"
          className={
            unackedCount > 0
              ? "flex items-center gap-1 rounded bg-level-error-bg px-2 py-0.5 font-semibold text-level-error"
              : "flex items-center gap-1 text-fg-subtle"
          }
        >
          ⚠ {unackedCount} unacked{alertLevel ? ` ${ALERT_LEVEL_NOUN[alertLevel]}` : ""}
        </Link>
      }
      session={
        <SessionIndicator
          state={session?.state ?? null}
          nextState={session?.nextState ?? null}
          nextAt={session?.nextAt ?? null}
          timeZone={uiConfig?.timezone ?? "UTC"}
        />
      }
      help={<HelpButton topics={HELP_TOPICS} />}
      connection={{
        state: badge.state,
        detail: badge.cause ? `${serverName} · ${badge.cause}` : serverName,
        title:
          "Whether pm-log-srv, the process that collects every log line, is alive. LIVE: it is publishing its heartbeat. OFFLINE: it announced a shutdown or its heartbeat stopped, or the log database cannot be read; the numbers then show only what was stored before.",
      }}
    />
  );
}
