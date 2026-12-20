/**
 * One figure with what it counts (design §9.9: any quantity, ratio or
 * score leads to its formula, sample and units): the value, the sample
 * counts, the scope, and the registry's definition, always shown; the
 * formula in Explain mode.
 */
import type { ReactNode } from "react";
import type { MetricT } from "@/api/schemas";
import { useExplain } from "@/components/shared/Explain";

interface MetricCardProps {
  /** The region's name: the metric's label unless given. */
  label?: string;
  metric: MetricT | undefined;
  value: ReactNode;
  /** Sample counts: "3 of 13", "n = 9, 1 censored". */
  sample?: ReactNode;
  scope?: string;
  children?: ReactNode;
}

export function MetricCard({ label, metric, value, sample, scope, children }: MetricCardProps) {
  const explain = useExplain();
  const name = label ?? metric?.label ?? "";
  return (
    <section aria-label={name} className="flex min-w-[12rem] flex-1 flex-col gap-1 rounded border border-line bg-panel p-3 text-xs">
      <h3 className="text-fg-dim">{name}</h3>
      <p className="font-mono text-lg text-fg">{value}</p>
      {sample && <p className="text-fg-dim">{sample}</p>}
      {metric && <p className="text-fg-faint">Unit: {metric.unit}</p>}
      {scope && <p className="text-fg-faint">{scope}</p>}
      {metric && <p className="leading-snug text-fg-dim">{metric.definition}</p>}
      {metric && explain && <p className="font-mono text-[11px] text-fg-faint">{metric.formula}</p>}
      {children}
    </section>
  );
}
