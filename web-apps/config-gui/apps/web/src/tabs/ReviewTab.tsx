import { useMemo, useState } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { yaml as yamlLang } from "@codemirror/lang-yaml";
import { githubLight, githubDark } from "@uiw/codemirror-theme-github";
import { SPLIT_FILES } from "@edumatcher/schema";
import { generateFiles, generateYaml, inlineCredentials } from "@edumatcher/yaml-codec";
import { useDisplayStore } from "@/shell/display.js";
import { useDraftStore } from "@/store/draftStore";
import { verify as verifyApi } from "@/api/client";
import { Panel, Section } from "@/components/layout/Panel";
import { FieldRow } from "@/components/fields/FieldRow";
import { TextInput } from "@/components/fields/inputs";
import { Switch } from "@/components/ui/Switch";
import { tabById } from "@/lib/tabs";
import { credentialsInFiles, setCredentialsInFiles } from "@/lib/apiKeys";
import { verifySummary, type VerifyFinding } from "@/lib/verifySummary";

export function ReviewTab() {
  const draft = useDraftStore((s) => s.draft);
  const update = useDraftStore((s) => s.update);
  const diagnostics = useDraftStore((s) => s.diagnostics);
  const theme = useDisplayStore((s) => s.theme);
  const warningsAcknowledged = useDraftStore((s) => s.warningsAcknowledged);
  const acknowledgeWarnings = useDraftStore((s) => s.acknowledgeWarnings);

  const [verifyState, setVerifyState] = useState<string | null>(null);
  const [verifyFindings, setVerifyFindings] = useState<VerifyFinding[]>([]);
  const [copied, setCopied] = useState(false);
  const [previewIndex, setPreviewIndex] = useState(0);

  const files = useMemo(() => generateFiles(draft), [draft]);
  const preview = files[Math.min(previewIndex, files.length - 1)]!;
  // The files merge back into exactly this one, so it is what gets verified.
  const yamlText = useMemo(() => generateYaml(inlineCredentials(draft)), [draft]);

  const errors = diagnostics.filter((d) => d.severity === "error");
  const warnings = diagnostics.filter((d) => d.severity === "warning");
  const canDownload = errors.length === 0 && (warnings.length === 0 || warningsAcknowledged);

  const grouped = useMemo(() => {
    const map = new Map<string, typeof diagnostics>();
    for (const d of diagnostics) {
      const list = map.get(d.tab) ?? [];
      list.push(d);
      map.set(d.tab, list);
    }
    return [...map.entries()];
  }, [diagnostics]);

  const download = () => {
    for (const file of files) {
      const blob = new Blob([file.text], { type: "text/yaml" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = file.name;
      a.click();
      // Revoking synchronously can cancel the download in some browsers.
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    }
  };

  const runVerify = async () => {
    setVerifyState("Running pm-cverifier…");
    setVerifyFindings([]);
    const result = await verifyApi(yamlText);
    if (!result.ok) {
      setVerifyState(result.message);
      return;
    }
    // What it found, not just its exit code (config-gui review 2026-12, C3).
    const summary = verifySummary(result.result);
    setVerifyState(summary.headline);
    setVerifyFindings(summary.findings);
  };

  return (
    <Panel
      tabId="review"
      title="Review & Export"
      intro="A final read-only pass. The YAML preview below is exactly what will be downloaded. Download is blocked while any error exists."
    >
      <Section title="Diagnostics summary">
        {diagnostics.length === 0 ? (
          <p className="text-sm text-success">✓ No issues. Configuration is valid.</p>
        ) : (
          grouped.map(([tab, list]) => (
            <div key={tab} className="mb-2">
              <h3 className="text-xs font-semibold uppercase text-fg-subtle">{tabById(tab)?.label ?? tab}</h3>
              <ul className="mt-1 space-y-1">
                {list.map((d, i) => (
                  <li
                    key={i}
                    className={
                      d.severity === "error"
                        ? "text-sm text-error"
                        : d.severity === "warning"
                          ? "text-sm text-warning"
                          : "text-sm text-fg-subtle"
                    }
                  >
                    {d.severity === "error" ? "✗" : d.severity === "warning" ? "!" : "i"} {d.message}
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
      </Section>

      <Section title="Output options">
        <FieldRow label="Download filename" help={{ text: "The name the browser gives the generated engine_config.yaml when you download it." }} path="output.filename">
          <TextInput
            aria-label="Download filename"
            value={draft.output.filename}
            onChange={(v) => update((d) => (d.output.filename = v))}
            className="w-72"
          />
        </FieldRow>
        <FieldRow
          label="Comment default fields"
          help={{ text: "Include the full commented reference block of all recognized fields and defaults.", cliFlag: "--comment-default-config-fields" }}
        >
          <Switch
            aria-label="Comment default fields"
            checked={draft.output.commentDefaultFields}
            onCheckedChange={(v) => update((d) => (d.output.commentDefaultFields = v))}
          />
        </FieldRow>
        <FieldRow
          label="Separate symbol and participant files"
          help={{
            text: `Write the symbols to ${SPLIT_FILES.symbols} and the participants to ${SPLIT_FILES.participants}, listed under 'include:' in the main file. Keeps a config with hundreds of either readable. Keep all three files in the same directory.`,
            cliFlag: "--split",
          }}
          path="output.splitIncludes"
        >
          <Switch
            aria-label="Separate symbol and participant files"
            checked={draft.output.splitIncludes}
            onCheckedChange={(v) => update((d) => (d.output.splitIncludes = v))}
          />
        </FieldRow>
        <FieldRow
          label="API credentials in separate files"
          help={{
            text:
              draft.apiGateways.length === 0
                ? "No API gateway is configured (Auxiliary Gateways), so there are no credentials to move."
                : "Keep the API keys out of the main file: each API gateway instance writes its credentials to its own file beside it, named with credentials_file (api_keys.yaml for a single instance, else api_keys_<instance>.yaml; rename one on the Auxiliary Gateways tab). The files hold secrets, so keep them out of version control. Off writes the credentials inline.",
            cliFlag: "--api-keys-for",
          }}
          path="apiGateways"
        >
          <Switch
            aria-label="API credentials in separate files"
            checked={credentialsInFiles(draft)}
            disabled={draft.apiGateways.length === 0}
            onCheckedChange={(v) => update((d) => setCredentialsInFiles(d, v))}
          />
          {draft.apiGateways.some((gw) => gw.credentialsFile !== undefined) && !credentialsInFiles(draft) && (
            <span className="text-sm text-fg-subtle">Some instances already use a file; on gives the rest one.</span>
          )}
        </FieldRow>
      </Section>

      <Section title="YAML preview" description="Comments in an imported file are not preserved on export; the GUI is a structural editor.">
        {files.length > 1 && (
          <div className="mb-2 flex gap-1" role="tablist" aria-label="Previewed file">
            {files.map((file, i) => (
              <button
                key={file.name}
                type="button"
                role="tab"
                aria-selected={file === preview}
                onClick={() => setPreviewIndex(i)}
                className={
                  file === preview
                    ? "rounded-md bg-accent px-3 py-1 text-sm text-accent-fg"
                    : "rounded-md border border-border px-3 py-1 text-sm hover:bg-muted"
                }
              >
                {file.name}
              </button>
            ))}
          </div>
        )}
        <div className="overflow-hidden rounded-md border border-border">
          <CodeMirror
            value={preview.text}
            height="380px"
            readOnly
            theme={theme === "dark" ? githubDark : githubLight}
            extensions={[yamlLang()]}
          />
        </div>
        <button
          type="button"
          onClick={() => {
            void navigator.clipboard.writeText(preview.text);
            setCopied(true);
            window.setTimeout(() => setCopied(false), 1500);
          }}
          className="mt-2 rounded-md border border-border px-3 py-1.5 text-sm hover:bg-muted"
        >
          {copied ? "Copied ✓" : "Copy to clipboard"}
        </button>
      </Section>

      <Section title="Export">
        {errors.length > 0 && (
          <p className="text-sm text-error">
            Resolve {errors.length} error{errors.length > 1 ? "s" : ""} before downloading.
          </p>
        )}
        {errors.length === 0 && warnings.length > 0 && !warningsAcknowledged && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" onChange={(e) => e.target.checked && acknowledgeWarnings()} />
            I understand {warnings.length} warning{warnings.length > 1 ? "s" : ""} will be included.
          </label>
        )}
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!canDownload}
            onClick={download}
            className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-accent-fg disabled:opacity-40"
          >
            Download {files.map((f) => f.name).join(", ")}
          </button>
          <button
            type="button"
            onClick={() => void runVerify()}
            className="rounded-md border border-border px-4 py-2 text-sm hover:bg-muted"
          >
            Verify with pm-cverifier
          </button>
          {verifyState && <span className="text-sm text-fg-subtle">{verifyState}</span>}
        </div>
        {verifyFindings.length > 0 && (
          <ul className="mt-2 space-y-1" aria-label="pm-cverifier findings">
            {verifyFindings.map((f, i) => (
              <li key={i} className={f.severity === "ERROR" ? "text-sm text-error" : "text-sm text-warning"}>
                {f.severity === "ERROR" ? "✗" : "!"} {f.code} {f.message}
                {f.path ? <span className="text-fg-subtle"> ({f.path})</span> : null}
              </li>
            ))}
          </ul>
        )}
      </Section>
    </Panel>
  );
}
