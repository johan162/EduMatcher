/**
 * Top bar (design §9.2): the shared bar with the symbol picker as its context
 * and company info as its tool.
 */

import { AppBar } from "../../shell/AppBar.js";
import type { ConnectionBadgeState } from "../../shell/ConnectionBadge.js";
import { HelpButton } from "../../shell/HelpButton.js";
import { SessionIndicator } from "../../shell/SessionIndicator.js";
import { SymbolPicker } from "../SymbolPicker.js";
import { CompanyButton } from "../company/CompanyButton.js";
import { HELP_TOPICS } from "../help/helpContent.js";
import { BookSettings } from "../shared/BookSettings.js";
import { useBookStore, type ConnectionState } from "../../store/useBookStore.js";
import appVersion from "../../version.json";

const CONNECTION: Record<ConnectionState, ConnectionBadgeState> = {
  LIVE: "live",
  RECONNECTING: "reconnecting",
  OFFLINE: "offline",
};

export function TopBar() {
  const connection = useBookStore((s) => s.connection());
  const source = useBookStore((s) => s.source);
  const session = useBookStore((s) => s.marketSession);
  const timeZone = useBookStore((s) => s.stats?.timezone ?? "UTC");

  return (
    <AppBar
      app="pm-book-ui"
      version={appVersion.version}
      context={<SymbolPicker />}
      session={
        <SessionIndicator
          state={session?.state ?? null}
          nextState={session?.nextState ?? null}
          nextAt={session?.nextAt ?? null}
          timeZone={timeZone}
        />
      }
      tools={<CompanyButton />}
      settings={<BookSettings />}
      help={<HelpButton topics={HELP_TOPICS} />}
      connection={{ state: CONNECTION[connection], detail: source || undefined }}
    />
  );
}
