/**
 * The help button of the bar and the panel it opens: topics on the left, the
 * chosen topic on the right. The text is data (`HelpTopic[]`, in each
 * application's `helpContent.ts`). `Ctrl+/` toggles it, Escape closes it.
 */

import { useEffect, useState } from "react";
import { CloseIcon, HelpIcon } from "./icons.js";

export interface HelpBlock {
  heading?: string;
  paragraphs?: string[];
  bullets?: string[];
  /** A glossary: each term in bold, then what it means. */
  terms?: { term: string; text: string }[];
  /** A literal example, in monospace. */
  example?: string;
  /** A callout: the thing to remember, or the usual mistake. */
  note?: string;
}

export interface HelpTopic {
  id: string;
  title: string;
  blocks: HelpBlock[];
}

function TopicBody({ topic }: { topic: HelpTopic }) {
  return topic.blocks.map((b, i) => (
    <section key={i}>
      {b.heading && <h4>{b.heading}</h4>}
      {b.paragraphs?.map((p, j) => <p key={j}>{p}</p>)}
      {b.terms && (
        <dl>
          {b.terms.map((t, j) => (
            <div key={j}>
              <dt>{t.term}</dt>
              <dd>{t.text}</dd>
            </div>
          ))}
        </dl>
      )}
      {b.bullets && (
        <ul>
          {b.bullets.map((li, j) => (
            <li key={j}>{li}</li>
          ))}
        </ul>
      )}
      {b.example && <pre>{b.example}</pre>}
      {b.note && <p className="ms-note">{b.note}</p>}
    </section>
  ));
}

/** Calls `toggle` on Ctrl+/ (Cmd+/ on macOS). */
export function useHelpShortcut(toggle: () => void): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "/") {
        e.preventDefault();
        toggle();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);
}

/** The button alone, for an application with its own help panel. */
export function HelpToggle({ open, onClick }: { open: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      className="ms-icon"
      onClick={onClick}
      aria-label="Help"
      aria-expanded={open}
      title="Help (Ctrl+/)"
    >
      <HelpIcon />
    </button>
  );
}

export function HelpButton({ topics }: { topics: HelpTopic[] }) {
  const [open, setOpen] = useState(false);
  const [toggle] = useState(() => () => setOpen((v) => !v));
  const [topicId, setTopicId] = useState(topics[0]!.id);
  const topic = topics.find((t) => t.id === topicId) ?? topics[0]!;
  useHelpShortcut(toggle);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <>
      <HelpToggle open={open} onClick={toggle} />
      {open && (
        <aside role="dialog" aria-label="Help" className="ms-help">
          <header>
            <h2>Help</h2>
            <button type="button" className="ms-icon" onClick={() => setOpen(false)} aria-label="Close help">
              <CloseIcon />
            </button>
          </header>
          <div className="ms-help-body">
            <nav aria-label="Help topics">
              {topics.map((t) => (
                <button key={t.id} type="button" onClick={() => setTopicId(t.id)} aria-current={t.id === topic.id}>
                  {t.title}
                </button>
              ))}
            </nav>
            <div className="ms-help-topic">
              <h3>{topic.title}</h3>
              <TopicBody topic={topic} />
            </div>
          </div>
        </aside>
      )}
    </>
  );
}
