import { create } from "zustand";
import {
  createBlankDraft,
  type Diagnostic,
  type EngineConfigDraft,
  type Persona,
} from "@edumatcher/schema";
import { evaluateDiagnostics } from "@edumatcher/diagnostics";
import { DEFAULT_KEY_TOKEN_LENGTH, MAX_KEY_TOKEN_LENGTH, MIN_KEY_TOKEN_LENGTH } from "@/lib/apiKeys";

// Bumped whenever the draft model changes shape; an older draft is not
// migrated, just no longer offered for restore. v3: monitor, locale
// session_timezone, log_server.client, API bus keys.
const DRAFT_KEY = "edumatcher.config-gui.draft.v3";
const PERSONA_KEY = "edumatcher.config-gui.persona.v1";
const TOUR_KEY = "edumatcher.config-gui.tour-seen.v1";
const KEY_LENGTH_KEY = "edumatcher.config-gui.api-key-length.v1";

interface StoredDraft {
  draft: EngineConfigDraft;
  savedAt: number;
}

function loadPersona(): Persona {
  const raw = localStorage.getItem(PERSONA_KEY);
  return raw === "INTERMEDIATE" || raw === "EXPERT" ? raw : "BEGINNER";
}

function loadKeyTokenLength(): number {
  const n = Number(localStorage.getItem(KEY_LENGTH_KEY));
  return Number.isInteger(n) && n >= MIN_KEY_TOKEN_LENGTH && n <= MAX_KEY_TOKEN_LENGTH
    ? n
    : DEFAULT_KEY_TOKEN_LENGTH;
}

let saveTimer: ReturnType<typeof setTimeout> | undefined;
function scheduleAutosave(draft: EngineConfigDraft): void {
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    const payload: StoredDraft = { draft, savedAt: Date.now() };
    try {
      localStorage.setItem(DRAFT_KEY, JSON.stringify(payload));
    } catch {
      /* storage full or unavailable — non-fatal for a local tool */
    }
  }, 500);
}

export function readAutosavedDraft(): StoredDraft | null {
  const raw = localStorage.getItem(DRAFT_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as StoredDraft;
  } catch {
    return null;
  }
}

interface DraftState {
  draft: EngineConfigDraft;
  persona: Persona;
  /** Token length of generated API keys: the last one used in the Generate keys dialog. */
  keyTokenLength: number;
  diagnostics: Diagnostic[];
  /** Field paths to briefly highlight (set by "Jump →" from diagnostics). */
  highlightedPaths: string[];
  /** Sections preserved as unmapped passthrough from the last import. */
  unmappedSections: string[];
  /** One-time acknowledgement that warnings will be included on export. */
  warningsAcknowledged: boolean;

  update: (mutator: (draft: EngineConfigDraft) => void) => void;
  replaceDraft: (draft: EngineConfigDraft, unmapped?: string[]) => void;
  newDraft: () => void;
  setPersona: (persona: Persona) => void;
  setKeyTokenLength: (length: number) => void;
  setHighlightedPaths: (paths: string[]) => void;
  acknowledgeWarnings: () => void;
}

function recompute(draft: EngineConfigDraft): Diagnostic[] {
  return evaluateDiagnostics(draft);
}

const initialDraft = createBlankDraft();

export const useDraftStore = create<DraftState>((set, get) => ({
  draft: initialDraft,
  persona: loadPersona(),
  keyTokenLength: loadKeyTokenLength(),
  diagnostics: recompute(initialDraft),
  highlightedPaths: [],
  unmappedSections: [],
  warningsAcknowledged: false,

  update: (mutator) => {
    const next = structuredClone(get().draft);
    mutator(next);
    scheduleAutosave(next);
    set({ draft: next, diagnostics: recompute(next), warningsAcknowledged: false });
  },

  replaceDraft: (draft, unmapped = []) => {
    scheduleAutosave(draft);
    set({
      draft,
      diagnostics: recompute(draft),
      unmappedSections: unmapped,
      warningsAcknowledged: false,
    });
  },

  newDraft: () => {
    const fresh = createBlankDraft();
    scheduleAutosave(fresh);
    set({
      draft: fresh,
      diagnostics: recompute(fresh),
      unmappedSections: [],
      warningsAcknowledged: false,
    });
  },

  setPersona: (persona) => {
    localStorage.setItem(PERSONA_KEY, persona);
    set({ persona });
  },

  setKeyTokenLength: (keyTokenLength) => {
    localStorage.setItem(KEY_LENGTH_KEY, String(keyTokenLength));
    set({ keyTokenLength });
  },

  setHighlightedPaths: (paths) => set({ highlightedPaths: paths }),

  acknowledgeWarnings: () => set({ warningsAcknowledged: true }),
}));

export function hasSeenTour(): boolean {
  return localStorage.getItem(TOUR_KEY) === "1";
}

export function markTourSeen(): void {
  localStorage.setItem(TOUR_KEY, "1");
}
