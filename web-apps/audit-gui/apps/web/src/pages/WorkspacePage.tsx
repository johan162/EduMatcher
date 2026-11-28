import type { Workspace } from "@/lib/workspaces";

/** A workspace this release does not ship: it says so, rather than showing an empty screen. */
export function NotInRelease({ workspace }: { workspace: Workspace }) {
  return (
    <div className="space-y-3">
      <h1 className="text-lg font-semibold">{workspace.name}</h1>
      <p className="text-sm text-fg-dim">{workspace.question}</p>
      <p className="text-sm">Not in this release.</p>
    </div>
  );
}
