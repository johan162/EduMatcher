/**
 * Local tabs whose choice is a URL parameter, so a link (and Back) lands on
 * the same tab. Arrow keys move between tabs (WAI-ARIA tabs pattern).
 */
import { useRef, type KeyboardEvent, type ReactNode } from "react";

export interface TabDef<K extends string> {
  key: K;
  name: string;
}

interface TabsProps<K extends string> {
  label: string;
  tabs: TabDef<K>[];
  active: K;
  onSelect: (key: K) => void;
  children: ReactNode;
}

export function Tabs<K extends string>({ label, tabs, active, onSelect, children }: TabsProps<K>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const current = tabs.find((t) => t.key === active) ?? tabs[0]!;
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = tabs.findIndex((t) => t.key === current.key);
    const next = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const tab = tabs[(next + tabs.length) % tabs.length]!;
    onSelect(tab.key);
    refs.current[tabs.indexOf(tab)]?.focus();
  };
  return (
    <div className="flex flex-col gap-2">
      <div role="tablist" aria-label={label} onKeyDown={onKeyDown} className="flex flex-wrap gap-1 border-b border-line text-xs">
        {tabs.map((t, i) => (
          <button
            key={t.key}
            ref={(node) => {
              refs.current[i] = node;
            }}
            type="button"
            role="tab"
            id={`tab-${label}-${t.key}`}
            aria-selected={t.key === current.key}
            tabIndex={t.key === current.key ? 0 : -1}
            onClick={() => onSelect(t.key)}
            className={`rounded-t px-2 py-1 ${t.key === current.key ? "bg-raised text-fg" : "text-fg-dim hover:text-fg"}`}
          >
            {t.name}
          </button>
        ))}
      </div>
      <div role="tabpanel" aria-label={current.name} aria-labelledby={`tab-${label}-${current.key}`}>
        {children}
      </div>
    </div>
  );
}
