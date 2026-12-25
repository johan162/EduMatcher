/** Application shell (design §7.1): top bar + nav rail + active view. */

import { Outlet } from "react-router-dom";
import { NavRail } from "./NavRail.js";
import { TopBar } from "./TopBar.js";

export function AppShell() {
  return (
    <div className="ms-app bg-bg text-fg">
      <TopBar />
      <div className="flex min-h-0 flex-1">
        <NavRail />
        <main className="min-w-0 flex-1 overflow-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
