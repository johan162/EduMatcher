/**
 * Theme and size, the two display settings every web application has.
 *
 * Both are kept in localStorage. A storage that throws (private mode) only
 * means the choice is not remembered. Without a stored choice the theme is
 * the operating system's; public/theme-init.js applies the same rule before
 * the first paint.
 */

import { create } from "zustand";

export type Theme = "dark" | "light";
export type FontSize = "XS" | "S" | "M" | "L" | "XL" | "XXL";

export const THEME_KEY = "marketsim-theme";
export const SIZE_KEY = "marketsim-size";

/** XS is the design size (16 px root); the others scale the whole page up. */
export const FONT_SIZE_FACTOR: Record<FontSize, number> = {
  XS: 1,
  S: 1.15,
  M: 1.25,
  L: 1.4,
  XL: 1.55,
  XXL: 1.85,
};
export const FONT_SIZE_ORDER = Object.keys(FONT_SIZE_FACTOR) as FontSize[];

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Not remembered; it still applies to this page.
  }
}

export function initialTheme(): Theme {
  const stored = read(THEME_KEY);
  if (stored === "dark" || stored === "light") return stored;
  return globalThis.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

function initialSize(): FontSize {
  const stored = read(SIZE_KEY);
  return FONT_SIZE_ORDER.find((size) => size === stored) ?? "XS";
}

interface DisplayStore {
  theme: Theme;
  fontSize: FontSize;
  setTheme: (theme: Theme) => void;
  toggleTheme: () => void;
  setFontSize: (fontSize: FontSize) => void;
}

export const useDisplayStore = create<DisplayStore>((set, get) => ({
  theme: initialTheme(),
  fontSize: initialSize(),
  setTheme: (theme) => {
    write(THEME_KEY, theme);
    set({ theme });
  },
  toggleTheme: () => get().setTheme(get().theme === "dark" ? "light" : "dark"),
  setFontSize: (fontSize) => {
    write(SIZE_KEY, fontSize);
    set({ fontSize });
  },
}));

/**
 * Reflect the settings onto the document: the `.dark` class the colour
 * variables key off, and CSS `zoom` on #root. Zoom, not a root font size,
 * because much of the text is set in fixed pixels. `--zoom` lets a layout
 * that fills the window divide the factor out again (`.ms-app`).
 */
function apply({ theme, fontSize }: Pick<DisplayStore, "theme" | "fontSize">): void {
  document.documentElement.classList.toggle("dark", theme === "dark");
  const root = document.getElementById("root");
  if (!root) return;
  const factor = String(FONT_SIZE_FACTOR[fontSize]);
  root.style.zoom = factor;
  root.style.setProperty("--zoom", factor);
}

/** Called once in main.tsx, before the first render. */
export function startDisplay(): void {
  apply(useDisplayStore.getState());
  useDisplayStore.subscribe(apply);
}
