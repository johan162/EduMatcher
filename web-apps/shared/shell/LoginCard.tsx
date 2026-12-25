/** The login page of the applications that need an API key. */

import { useState, type FormEvent } from "react";

export interface LoginCardProps {
  /** The name shown, e.g. `pm-trading-ui`. */
  app: string;
  version: string;
  /** What the application is for, in a few words. */
  tagline: string;
  /** Which key to use, and what happens to it. */
  hint: string;
  busy: boolean;
  error: string | null;
  onSubmit: (key: string) => void;
}

export function LoginCard({ app, version, tagline, hint, busy, error, onSubmit }: LoginCardProps) {
  const [key, setKey] = useState("");
  const candidate = key.trim();

  function submit(e: FormEvent) {
    e.preventDefault();
    if (candidate && !busy) onSubmit(candidate);
  }

  return (
    <main className="ms-login">
      <form onSubmit={submit}>
        <div className="ms-brand">
          <h1 className="ms-word">MarketSim</h1>
          <span className="ms-name">{app}</span>
          <span className="ms-version">v{version}</span>
        </div>
        <p>{tagline}</p>
        <label htmlFor="api-key">API key</label>
        <input
          id="api-key"
          type="password"
          autoFocus
          autoComplete="off"
          spellCheck={false}
          value={key}
          onChange={(e) => setKey(e.target.value)}
          aria-invalid={error !== null}
          aria-describedby={error ? "login-error" : undefined}
        />
        {error && (
          <p id="login-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy || candidate === ""}>
          {busy ? "Connecting…" : "Connect"}
        </button>
        <p className="ms-dim">{hint}</p>
      </form>
    </main>
  );
}
