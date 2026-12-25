/**
 * Viewer preferences, persisted to localStorage (lib/storage.ts: a storage
 * that throws only means the choice is not remembered).
 *
 * Client-only: there is no account to attach them to. Font size lives in its
 * own store (src/shell/display.ts), as the theme does.
 */

import { create } from "zustand";
import { persist } from "zustand/middleware";
import { prefsStorage } from "../lib/storage.js";

/**
 * How a stat tile shows its threshold colour (Grafana's two stat modes,
 * design §13): on the value, or as the tile's background.
 */
export type StatColorMode = "value" | "background";

/** Row counts offered by the paged tables; 0 is all of them. */
export const PAGE_SIZES = [10, 30, 50, 100, 0] as const;

interface PrefsStore {
  statColorMode: StatColorMode;
  /** Books per page in the Order books table. See `PAGE_SIZES`. */
  booksPageSize: number;
  /** Participants per page in the Participants table. */
  participantsPageSize: number;
  setStatColorMode: (mode: StatColorMode) => void;
  setBooksPageSize: (rows: number) => void;
  setParticipantsPageSize: (rows: number) => void;
}

export const usePrefsStore = create<PrefsStore>()(
  persist(
    (set) => ({
      statColorMode: "value",
      booksPageSize: 30,
      participantsPageSize: 30,
      setStatColorMode: (statColorMode) => set({ statColorMode }),
      setBooksPageSize: (booksPageSize) => set({ booksPageSize }),
      setParticipantsPageSize: (participantsPageSize) => set({ participantsPageSize }),
    }),
    { name: "dash-prefs", storage: prefsStorage },
  ),
);
