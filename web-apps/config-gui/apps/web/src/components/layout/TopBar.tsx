import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { PERSONAS, type Persona } from "@edumatcher/schema";
import { useDraftStore } from "@/store/draftStore";
import { importYaml } from "@/api/client";
import { Select } from "@/components/ui/Select";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { AppBar } from "@/shell/AppBar.js";
import { HelpButton } from "@/shell/HelpButton.js";
import { HELP_TOPICS } from "../help/helpContent";
import appVersion from "../../version.json";

const PERSONA_LABELS: Record<Persona, string> = {
  BEGINNER: "Beginner",
  INTERMEDIATE: "Intermediate",
  EXPERT: "Expert",
};

export function TopBar() {
  const persona = useDraftStore((s) => s.persona);
  const setPersona = useDraftStore((s) => s.setPersona);
  const commentDefaults = useDraftStore((s) => s.draft.output.commentDefaultFields);
  const update = useDraftStore((s) => s.update);
  const replaceDraft = useDraftStore((s) => s.replaceDraft);
  const newDraft = useDraftStore((s) => s.newDraft);

  const fileRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const [toast, setToast] = useState<string | null>(null);
  const [confirmNew, setConfirmNew] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const [importNotes, setImportNotes] = useState<string[]>([]);

  const showToast = (message: string) => {
    setToast(message);
    window.setTimeout(() => setToast(null), 2500);
  };

  const onImportFiles = async (files: File[]) => {
    setImportError(null);
    try {
      const contents = await Promise.all(files.map(async (f) => ({ name: f.name, text: await f.text() })));
      const { draft, unmapped, notes } = await importYaml(contents);
      replaceDraft(draft, unmapped);
      navigate("/review");
      // A note changes what export writes, so it must be read, not toasted away.
      setImportNotes(notes);
      showToast(
        unmapped.length > 0
          ? `Imported. ${unmapped.length} unmapped section(s) preserved.`
          : "Imported successfully.",
      );
    } catch (err) {
      setImportError(err instanceof Error ? err.message : "Import failed.");
    }
  };

  return (
    <>
      <AppBar
        app="pm-config-ui"
        version={appVersion.version}
        context={
          <>
            <label className="sr-only" htmlFor="persona-select">
              Experience level
            </label>
            <Select
              id="persona-select"
              aria-label="Experience level"
              value={persona}
              onValueChange={(v) => setPersona(v as Persona)}
              options={PERSONAS.map((p) => ({ value: p, label: PERSONA_LABELS[p] }))}
            />
          </>
        }
        tools={
          <>
            {/* Same field as the Review tab's switch, so the two always agree. */}
            <label
              className="ms-tool"
              title="Add a commented-out header listing every optional section and field at its default value, ready to uncomment (pm-config-gen --comment-default-config-fields)."
            >
              <input
                type="checkbox"
                aria-label="Comment defaults"
                checked={commentDefaults}
                onChange={(e) => {
                  const checked = e.target.checked;
                  update((d) => (d.output.commentDefaultFields = checked));
                }}
                className="accent-accent"
              />
              Comment defaults
            </label>

            <input
              ref={fileRef}
              type="file"
              accept=".yaml,.yml"
              multiple
              className="hidden"
              onChange={(e) => {
                const files = [...(e.target.files ?? [])];
                if (files.length > 0) void onImportFiles(files);
                e.target.value = "";
              }}
            />
            <button type="button" className="ms-tool" onClick={() => fileRef.current?.click()}>
              Import
            </button>
            <button type="button" className="ms-tool" onClick={() => setConfirmNew(true)}>
              New
            </button>
            <button
              type="button"
              className="ms-tool ms-primary"
              onClick={() => showToast("Draft saved to this browser.")}
            >
              Save
            </button>
          </>
        }
        help={<HelpButton topics={HELP_TOPICS} />}
      />

      {toast && (
        <div className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-md bg-fg px-4 py-2 text-sm text-bg shadow-lg">
          {toast}
        </div>
      )}

      <ConfirmDialog
        open={confirmNew}
        onOpenChange={setConfirmNew}
        title="Start a new draft?"
        description="This discards the current draft (a copy remains autosaved in this browser until you edit the new one). Continue?"
        confirmLabel="New draft"
        onConfirm={() => {
          newDraft();
          navigate("/basics");
          showToast("Started a new draft.");
        }}
      />

      <ConfirmDialog
        open={importError !== null}
        onOpenChange={(o) => !o && setImportError(null)}
        title="Import failed"
        description={importError}
        confirmLabel="OK"
        cancelLabel="Close"
        onConfirm={() => setImportError(null)}
      />
      <ConfirmDialog
        open={importNotes.length > 0}
        onOpenChange={(o) => !o && setImportNotes([])}
        title="Imported, with a note"
        description={importNotes.join(" ")}
        confirmLabel="OK"
        cancelLabel="Close"
        onConfirm={() => setImportNotes([])}
      />
    </>
  );
}
