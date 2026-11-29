import { NavLink } from "react-router-dom";
import { WORKSPACE_GROUPS } from "@/lib/workspaces";

/** The workspaces, in their workflow groups (design §9.1). */
export function Sidebar() {
  return (
    <nav aria-label="Workspaces" className="w-56 shrink-0 overflow-y-auto border-r border-line bg-panel py-3">
      {WORKSPACE_GROUPS.map(({ group, items }) => (
        // A group of links: its label beside the list, not an item of it.
        <div key={group} role="group" aria-label={group} className="mb-3 px-2">
          <p aria-hidden="true" className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wide text-fg-mute">
            {group}
          </p>
          <ul className="space-y-0.5">
          {items.map(({ path, name, Icon, built }) => (
            <li key={path}>
              <NavLink
                to={path}
                className={({ isActive }) =>
                  `flex items-center gap-2 rounded px-3 py-1.5 text-sm ${
                    isActive ? "bg-accent text-accent-fg" : built ? "text-fg-dim hover:bg-raised hover:text-fg" : "text-fg-faint hover:bg-raised"
                  }`
                }
              >
                <Icon size={14} aria-hidden="true" />
                {name}
              </NavLink>
            </li>
          ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}
