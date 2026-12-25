/** The connection indicator of the top bar: a dot and a word, then the source of the data. */

export type ConnectionBadgeState = "live" | "connecting" | "reconnecting" | "offline";

export interface ConnectionBadgeProps {
  state: ConnectionBadgeState;
  /** Where the data comes from, or why it is not live. */
  detail?: string;
  title?: string;
}

export function ConnectionBadge({ state, detail, title }: ConnectionBadgeProps) {
  return (
    <span role="status" data-testid="connection-badge" data-state={state} title={title ?? detail} className="ms-conn">
      <span className="ms-conn-dot" aria-hidden="true" />
      <span className="ms-conn-word">{state.toUpperCase()}</span>
      {detail && <span className="ms-dim ms-drop-1">{detail}</span>}
    </span>
  );
}
