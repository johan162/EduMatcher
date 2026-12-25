/**
 * The top bar of every MarketSim web application.
 *
 *   [About] MarketSim pm-xxx v1.0.1 | context | session ... tools | Theme Settings Help | connection | identity Log out
 *
 * An application fills the slots it has a function for and leaves out the
 * rest; the order, sizes and colours are the same everywhere.
 *
 * In a narrow window the bar drops text in steps (`data-narrow`, shell.css),
 * so nothing wraps or leaves the window: first the clock and the source of the
 * data, then the next session phase and the role, then the text of tools.
 */

import { useEffect, useState, type ReactNode } from "react";
import { AboutButton } from "./AboutButton.js";
import { ConnectionBadge, type ConnectionBadgeProps } from "./ConnectionBadge.js";
import { FONT_SIZE_FACTOR, useDisplayStore } from "./display.js";
import { LogOutIcon, MoonIcon, SunIcon } from "./icons.js";
import { SettingsMenu } from "./SettingsMenu.js";

const ROLE_LABEL: Record<string, string> = {
  ADMIN: "Admin",
  TRADER: "Trader",
  MARKET_MAKER: "Market maker",
};

/** Bar widths, in the page's own pixels, below which another step is dropped. */
const STEPS = [1440, 1280, 1140];

function useNarrow(): number {
  const factor = FONT_SIZE_FACTOR[useDisplayStore((s) => s.fontSize)];
  const [width, setWidth] = useState(() => window.innerWidth);
  useEffect(() => {
    const onResize = () => setWidth(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  return STEPS.filter((step) => width / factor < step).length;
}

export interface AppBarProps {
  /** The name shown, e.g. `pm-trading-ui`. */
  app: string;
  version: string;
  /** What the page is about: a symbol picker, a status, a selected collection. */
  context?: ReactNode;
  session?: ReactNode;
  tools?: ReactNode;
  /** The application's own settings, below theme and font size. */
  settings?: ReactNode;
  help: ReactNode;
  connection?: ConnectionBadgeProps;
  identity?: { id: string | null; role: string | null; onLogout: () => void };
}

export function AppBar({ app, version, context, session, tools, settings, help, connection, identity }: AppBarProps) {
  const theme = useDisplayStore((s) => s.theme);
  const toggleTheme = useDisplayStore((s) => s.toggleTheme);
  const other = theme === "dark" ? "light" : "dark";

  return (
    <header className="ms-bar" data-narrow={useNarrow()}>
      <div className="ms-brand">
        <AboutButton app={app} version={version} />
        <span className="ms-word">MarketSim</span>
        <span className="ms-name">{app}</span>
        <span className="ms-version">v{version}</span>
      </div>
      {context && <div className="ms-context">{context}</div>}
      {session && <div className="ms-session-slot">{session}</div>}

      <div className="ms-right">
        {tools}
        <button
          type="button"
          className="ms-icon"
          onClick={toggleTheme}
          aria-label={`Theme: ${theme}`}
          title={`Theme: ${theme}. Click for ${other}.`}
        >
          {theme === "dark" ? <SunIcon /> : <MoonIcon />}
        </button>
        <SettingsMenu>{settings}</SettingsMenu>
        {help}
        {connection && <ConnectionBadge {...connection} />}
        {identity && (
          <>
            {identity.id && <span className="ms-dim">{identity.id}</span>}
            {identity.role && <span className="ms-dim ms-drop-2">{ROLE_LABEL[identity.role] ?? identity.role}</span>}
            <button
              type="button"
              className="ms-icon"
              onClick={identity.onLogout}
              aria-label="Log out"
              title="Log out"
            >
              <LogOutIcon />
            </button>
          </>
        )}
      </div>
    </header>
  );
}
