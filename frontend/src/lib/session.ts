import { readJson, writeJson } from "./storage";

const KEY = "documind.session";
/** Must match backend/app/core/session.py */
export const SESSION_ID_RE = /^[A-Za-z0-9_-]{8,64}$/;

export function newSessionId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  // Fallback for non-secure contexts (plain-http LAN testing), where randomUUID is missing.
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** The browser's session ID: every document, vector and chat on the server is scoped to it. */
export function loadSessionId(): string {
  const stored = readJson<string | null>(KEY, null);
  if (stored && SESSION_ID_RE.test(stored)) return stored;
  const fresh = newSessionId();
  writeJson(KEY, fresh);
  return fresh;
}

export function saveSessionId(id: string): void {
  writeJson(KEY, id);
}
