/**
 * The three ways a request can fail, kept distinct so a screen can say which:
 *
 * - `ApiError`: the gateway answered with its error envelope
 *   (`{"error": {"code", "message", ...}}`), e.g. `403 SCOPE_DENIED` or
 *   `503 AUDIT_SOURCE_UNAVAILABLE`; `reason` carries the stable reason code.
 * - `ContractError`: the gateway answered 2xx but the body does not match the
 *   released contract. Shown as an error -- never as an empty table.
 * - `NetworkError`: no answer at all (gateway down, proxy misconfigured).
 */

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly field?: string,
    /** The stable reason code of a 409/503 (`SOURCE_MISSING`, ...). */
    public readonly reason?: string,
    /** The rest of the envelope: a filter's `clause` and `suggestions`, ... */
    public readonly detail: Readonly<Record<string, unknown>> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export class ContractError extends Error {
  constructor(
    public readonly path: string,
    message: string,
  ) {
    super(message);
    this.name = "ContractError";
  }
}

export class NetworkError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "NetworkError";
  }
}

/** A filter (`q`) the server would not parse, with what it suggests. */
export interface FilterRefusal {
  message: string;
  clause: string | null;
  suggestions: string[];
  /** The field name or value in `clause` the suggestions would replace. */
  term: string | null;
}

export function filterRefusal(error: unknown): FilterRefusal | null {
  if (!(error instanceof ApiError) || error.code !== "VALIDATION" || error.field !== "q") return null;
  const { clause, suggestions, term } = error.detail;
  return {
    message: error.message,
    clause: typeof clause === "string" ? clause : null,
    suggestions: Array.isArray(suggestions) ? suggestions.filter((s): s is string => typeof s === "string") : [],
    term: typeof term === "string" ? term : null,
  };
}

/** True for the refusals a user cannot fix by retrying: 403s. */
export function isForbidden(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status === 403;
}
