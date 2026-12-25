import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { apiFetch } from "@/api/apiFetch";
import { ApiError, NetworkError } from "@/api/errors";
import { Status } from "@/api/schemas";
import { useAuthStore } from "@/store/useAuthStore";
import { LoginCard } from "@/shell/LoginCard.js";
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
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Already logged in (back navigation): go to the role's landing page.
  useEffect(() => {
    if (role) navigate(from, { replace: true });
  }, [role, navigate, from]);

  async function onSubmit(candidate: string) {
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
    <LoginCard
      app="pm-audit-ui"
      version={appVersion.version}
      tagline="Audit evidence review, read-only"
      hint="Use the key of an ADMIN gateway: audit evidence is ADMIN-only. The key is kept in memory for this tab only."
      busy={busy}
      error={error}
      onSubmit={(key) => void onSubmit(key)}
    />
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
