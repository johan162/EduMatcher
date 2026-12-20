/**
 * "Copy as API/CLI" (design §8.1, §9.3): every response's `reproduce`
 * block as a command to paste: the API request as `curl` (the key as a
 * shell variable, never the key itself) and, when one exists, the
 * `pm-audit-cli`/`pm-audit-replay` command line for the same snapshot and
 * filter; when none does, the reason why.
 */
import { useState } from "react";
import type { z } from "zod";
import type { Reproduce } from "@/api/schemas";

export type ReproduceT = z.infer<typeof Reproduce>;

/** The key's shell variable in a copied command. */
export const KEY_VARIABLE = "EDUMATCHER_API_KEY";

export function curlOf(reproduce: ReproduceT, origin: string): string {
  return `curl -H "Authorization: Bearer $` + `${KEY_VARIABLE}" '${origin}${reproduce.api.url}'`;
}

export function CopyAsApi({ reproduce }: { reproduce: ReproduceT }) {
  const [copied, setCopied] = useState<string | null>(null);
  const copy = (what: string, text: string) => {
    void navigator.clipboard?.writeText(text);
    setCopied(what);
  };
  const button = "rounded bg-raised px-1.5 py-0.5 hover:bg-elevated disabled:opacity-60";
  return (
    <span className="flex flex-wrap items-center gap-1.5 text-fg-dim">
      <button type="button" onClick={() => copy("API", curlOf(reproduce, window.location.origin))} className={button}>
        Copy as API
      </button>
      <button
        type="button"
        disabled={!reproduce.cli}
        title={reproduce.cli ? reproduce.cli.note : (reproduce.cli_reason ?? "No command line gives this view")}
        onClick={() => reproduce.cli && copy("CLI", reproduce.cli.command)}
        className={button}
      >
        Copy as CLI
      </button>
      {copied && <span role="status">{copied} command copied.</span>}
    </span>
  );
}
