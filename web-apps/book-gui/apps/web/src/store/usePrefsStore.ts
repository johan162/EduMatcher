/**
 * Viewer preferences, persisted to localStorage (design §9.6, §9.7).
 *
 * Client-only: there is no account to attach them to. Font size lives in its
 * own store (src/shell/display.ts), as the theme does.
 */

import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { MaxLevels } from "../lib/ladder.js";

export const MAX_LEVELS_ORDER: MaxLevels[] = ["fit", 10, 20, 50];

interface PrefsStore {
  /** pm-viewer's `--zebra-lines`: off by default. */
  zebra: boolean;
  /** pm-viewer's `--depth`: "fit" fills the screen. */
  maxLevels: MaxLevels;
  /** Where `/` takes you. */
  lastSymbol: string | null;

  setZebra: (zebra: boolean) => void;
  setMaxLevels: (maxLevels: MaxLevels) => void;
  setLastSymbol: (sym: string) => void;
}

export const usePrefsStore = create<PrefsStore>()(
  persist(
    (set) => ({
      zebra: false,
      maxLevels: "fit",
      lastSymbol: null,

      setZebra: (zebra) => set({ zebra }),
      setMaxLevels: (maxLevels) => set({ maxLevels }),
      setLastSymbol: (lastSymbol) => set({ lastSymbol }),
    }),
    { name: "book-prefs" },
  ),
);
