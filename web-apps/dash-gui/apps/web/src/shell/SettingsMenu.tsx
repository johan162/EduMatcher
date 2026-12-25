/** The settings button of the bar: theme and font size, then the application's own settings. */

import { useEffect, useState, type ReactNode } from "react";
import { FONT_SIZE_ORDER, useDisplayStore, type Theme } from "./display.js";
import { SettingsIcon } from "./icons.js";

const THEMES: { value: Theme; label: string }[] = [
  { value: "dark", label: "Dark" },
  { value: "light", label: "Light" },
];

/** A titled row of choices, one of them active. */
export function SettingsChoice<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div className="ms-setting">
      <span>{label}</span>
      <div role="radiogroup" aria-label={label} className="ms-choices">
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={option.value === value}
            onClick={() => onChange(option.value)}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}

const SIZES = FONT_SIZE_ORDER.map((size) => ({ value: size, label: size }));

export function SettingsMenu({ children }: { children?: ReactNode }) {
  const [open, setOpen] = useState(false);
  const { theme, setTheme, fontSize, setFontSize } = useDisplayStore();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className="ms-settings">
      <button
        type="button"
        className="ms-icon"
        onClick={() => setOpen((v) => !v)}
        aria-label="Settings"
        aria-expanded={open}
        title="Settings"
      >
        <SettingsIcon />
      </button>
      {open && (
        <>
          <div className="ms-backdrop" onClick={() => setOpen(false)} aria-hidden="true" />
          <div role="group" aria-label="Settings" className="ms-menu">
            <h3>Settings</h3>
            <SettingsChoice label="Theme" options={THEMES} value={theme} onChange={setTheme} />
            <SettingsChoice label="Font size" options={SIZES} value={fontSize} onChange={setFontSize} />
            {children}
          </div>
        </>
      )}
    </div>
  );
}
