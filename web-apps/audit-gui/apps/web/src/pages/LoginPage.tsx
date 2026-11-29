import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { KeyRound, Loader2 } from "lucide-react";
import { apiFetch } from "@/api/apiFetch";
import { ApiError, NetworkError } from "@/api/errors";
import { Status } from "@/api/schemas";
import { useAuthStore } from "@/store/useAuthStore";
import appVersion from "../version.json";

/**
 * Login with an API key, probed with `GET /api/v1/status`, which answers the
 * gateway id and its engine role in one call. The key is passed to the probe
 * explicitly and stored only once it has proved valid, and only in memory
 * (useAuthStore), so a reload asks for it again.
 */
export function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  // Where the reader was going (a deep link opened in a new session): back there after the key.
  const from = (location.state as { from?: string } | null)?.from ?? "/overview";
  const login = useAuthStore((s) => s.login);
  const role = useAuthStore((s) => s.role);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Already logged in (back navigation): go to the role's landing page.
  useEffect(() => {
    if (role) navigate(from, { replace: true });
  }, [role, navigate, from]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const candidate = key.trim();
    if (!candidate || busy) return;
    setBusy(true);
    setError(null);
    try {
      const status = await apiFetch("/api/v1/status", Status, { apiKey: candidate });
      if (status.gateway_role !== "ADMIN") {
        throw new ApiError(403, "ROLE_DENIED", `This is a ${status.gateway_role} key. The audit GUI reads ADMIN-only evidence: log in with an ADMIN gateway's key.`);
      }
      login(candidate, status.gateway_id, "ADMIN");
      navigate(from, { replace: true });
    } catch (err) {
      setError(describeLoginError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex h-screen items-center justify-center bg-app text-fg">
      <form onSubmit={onSubmit} className="w-[400px] rounded-lg border border-line bg-panel p-6 shadow-xl">
        <div className="flex items-baseline gap-2">
          <h1 className="font-mono text-lg font-bold">MarketSim</h1>
          <span className="font-mono text-xs text-brand-version">v{appVersion.version}</span>
        </div>
        <p className="text-sm text-fg-dim">Financial Market Simulator</p>
        <p className="mb-6 text-xs text-fg-faint">Audit evidence review, read-only · pm-audit-ui</p>
        <label htmlFor="api-key" className="mb-1 block text-xs text-fg-dim">
          API key
        </label>
        <div className="relative">
          <KeyRound size={14} aria-hidden="true" className="absolute left-2 top-1/2 -translate-y-1/2 text-fg-faint" />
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
            className="w-full rounded border border-line bg-raised py-2 pl-7 pr-2 font-mono text-sm"
          />
        </div>
        {error && (
          <p id="login-error" role="alert" className="mt-2 text-xs text-ask">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy || key.trim() === ""}
          className="mt-5 flex w-full items-center justify-center gap-2 rounded bg-accent py-2 text-sm font-medium text-accent-fg disabled:cursor-not-allowed disabled:opacity-40"
        >
          {busy && <Loader2 size={14} className="animate-spin" aria-hidden="true" />}
          Connect
        </button>
        <p className="mt-4 text-[11px] leading-relaxed text-fg-faint">
          Use the key of an ADMIN gateway: audit evidence is ADMIN-only. The key is kept in memory for
          this tab only.
        </p>
      </form>
    </main>
  );
}

/** Only a 401 means the key is unknown; a 403 is a known key that is refused. */
export function describeLoginError(err: unknown): string {
  if (err instanceof NetworkError) return "Cannot reach the API gateway. Is pm-api-gwy running?";
  if (err instanceof ApiError) {
    if (err.status === 401) return "Invalid API key.";
    if (err.code === "READ_ONLY") return "This is a read-only key. The audit GUI needs an ADMIN gateway's key.";
    if (err.code === "ROLE_DENIED") return err.message;
    if (err.status === 503) return "Gateway reached, but the engine did not answer. Is pm-engine running?";
    return `${err.code}: ${err.message}`;
  }
  return err instanceof Error ? err.message : "Login failed.";
}
