/**
 * localStorage wrapper that never throws. Storage can be unavailable (private browsing,
 * disabled cookies, sandboxed iframes) or full; the app then simply doesn't persist.
 */
export function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key);
    return raw === null ? fallback : (JSON.parse(raw) as T);
  } catch {
    return fallback;
  }
}

export function writeJson(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Quota exceeded or storage disabled: persistence is best-effort.
  }
}

export function removeKey(key: string): void {
  try {
    window.localStorage.removeItem(key);
  } catch {
    // ignore
  }
}

type Area = "local" | "session";

function storageFor(area: Area): Storage {
  return area === "local" ? window.localStorage : window.sessionStorage;
}

export function readText(key: string, area: Area = "local"): string | null {
  try {
    return storageFor(area).getItem(key);
  } catch {
    return null;
  }
}

export function writeText(key: string, value: string, area: Area = "local"): void {
  try {
    storageFor(area).setItem(key, value);
  } catch {
    // ignore
  }
}

export function removeText(key: string, area: Area = "local"): void {
  try {
    storageFor(area).removeItem(key);
  } catch {
    // ignore
  }
}
