/**
 * The order outcome funnel (design §9.5, §9.10): what happened to a
 * gateway's order entries, as left-to-right bars (never a pie), from
 * `/participants`' `outcomes`. Each bar is a share of the submitted
 * entries; *scale* lets compare mode put two funnels on one scale.
 */
import type { OutcomesT } from "@/api/schemas";
import { count, percent } from "@/lib/format";

export const END_LABEL: Record<string, string> = {
  filled: "Filled",
  "cancel.owner": "Owner-cancelled",
  "cancel.system": "System-cancelled",
  expired: "Expired",
  open: "Still open",
};

function Bar({ label, n, of, scale, detail, level }: { label: string; n: number; of: number; scale: number; detail?: string; level: number }) {  // prettier-ignore
  return (
    <tr className="border-t border-line">
      <th scope="row" className="whitespace-nowrap py-0.5 pr-2 text-left font-normal" style={{ paddingLeft: `${level}rem` }}>
        {label}
      </th>
      <td className="pr-2 text-right font-mono">{count(n)}</td>
      <td className="w-full">
        <div className="h-3 rounded-sm bg-raised">
          <div data-bar className="h-3 rounded-sm bg-accent" style={{ width: `${scale ? (100 * n) / scale : 0}%` }} />
        </div>
      </td>
      <td className="whitespace-nowrap pl-2 text-fg-dim">{of ? percent(n / of, 0) : "—"}</td>
      <td className="whitespace-nowrap pl-2 text-fg-dim">{detail ?? ""}</td>
    </tr>
  );
}

export function Funnel({ outcomes: o, label = "Order outcomes", scale }: { outcomes: OutcomesT; label?: string; scale?: number }) {  // prettier-ignore
  const top = scale ?? o.submitted;
  const reasons = Object.entries(o.reject_reasons).map(([code, n]) => `${n} ${code}`).join(", ");
  return (
    <section aria-label={label} className="space-y-1 text-xs">
      <h3 className="font-semibold">{label}</h3>
      <table className="w-full">
        <caption className="sr-only">{label}: submitted, rejected or admitted, and each admitted order's end</caption>
        <tbody>
          <Bar label="Submitted" n={o.submitted} of={o.submitted} scale={top} level={0} />
          <Bar label="Rejected" n={o.rejected} of={o.submitted} scale={top} level={1} detail={reasons || undefined} />
          <Bar label="Admitted" n={o.admitted} of={o.submitted} scale={top} level={1} />
          {o.ends.map((e) => (
            <Bar
              key={`${e.end}-${e.reason ?? ""}`}
              label={`${END_LABEL[e.end] ?? e.end}${e.reason ? `: ${e.reason}` : ""}`}
              n={e.orders}
              of={o.admitted}
              scale={top}
              level={2}
              detail={e.partially_filled ? `${e.partially_filled} partially filled` : undefined}
            />
          ))}
        </tbody>
      </table>
      <p className="text-fg-faint">
        Order entries only: quote legs are counted apart. Each admitted order ends once; partially filled orders are
        counted within their end. Shares are of the submitted (rejected, admitted) and of the admitted entries (ends).
      </p>
    </section>
  );
}
