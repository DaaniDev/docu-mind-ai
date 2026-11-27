import { useCallback, useEffect, useState } from "react";
import { API_BASE, ApiError, type ApiClient, isAbort, messageOf } from "../lib/api";
import type { ServerConfig } from "../types/api";

export type ServerState =
  | { status: "connecting" }
  /** Slow or 50x responses: free hosts sleep when idle and take up to a minute to wake */
  | { status: "waking"; since: number; wakeUrl: string | null }
  | { status: "ready"; config: ServerConfig }
  | { status: "error"; message: string };

const WAKING_AFTER_MS = 2500;
const RETRY_EVERY_MS = 3000;
const ATTEMPT_TIMEOUT_MS = 20_000;
// Hosted builds wait out a cold start; in development a stopped backend should fail fast.
const GIVE_UP_AFTER_MS = API_BASE ? 120_000 : 6_000;
/** Opening this in a tab is a real browser visit, which wakes hosts that ignore API calls. */
const WAKE_URL = API_BASE ? `${API_BASE}/api/health` : null;

/** Worth retrying: the server is asleep, starting, or not reachable yet. */
export function isWakeable(exc: unknown): boolean {
  if (!(exc instanceof ApiError)) return false;
  return exc.code === "network_error" || [502, 503, 504].includes(exc.status);
}

/**
 * Best effort: a sleeping free container may wake only on a browser visit, not on fetch().
 * A hidden frame makes the browser navigate to the API once, which looks like a visit.
 */
function nudgeAwake() {
  if (!WAKE_URL || typeof document === "undefined") return;
  const frame = document.createElement("iframe");
  frame.src = WAKE_URL;
  frame.hidden = true;
  frame.setAttribute("aria-hidden", "true");
  frame.tabIndex = -1;
  document.body.appendChild(frame);
  window.setTimeout(() => frame.remove(), 60_000);
}

export function useServer(client: ApiClient) {
  const [state, setState] = useState<ServerState>({ status: "connecting" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let controller: AbortController | null = null;
    let retryTimer: number | undefined;
    const started = Date.now();
    let nudged = false;

    const waking = window.setTimeout(() => {
      if (!cancelled) setState({ status: "waking", since: started, wakeUrl: WAKE_URL });
    }, WAKING_AFTER_MS);

    const tryOnce = () => {
      controller = new AbortController();
      const timeout = window.setTimeout(() => controller?.abort(), ATTEMPT_TIMEOUT_MS);
      client
        .config(controller.signal)
       .then((config) => {
          if (cancelled) return;
          window.clearTimeout(waking);
          setState({ status: "ready", config });
        })
        .catch((exc: unknown) => {
          if (cancelled) return;
          const timedOut = isAbort(exc); // our own per-attempt timeout
          if ((timedOut || isWakeable(exc)) && Date.now() - started < GIVE_UP_AFTER_MS) {
            if (!nudged) {
              nudged = true;
              nudgeAwake();
            }
            setState({ status: "waking", since: started, wakeUrl: WAKE_URL });
            retryTimer = window.setTimeout(tryOnce, RETRY_EVERY_MS);
            return;
          }
          window.clearTimeout(waking);
          setState({
            status: "error",
            message: timedOut
              ? "The server didn't respond in time."
              : messageOf(exc),
          });
        })
        .finally(() => window.clearTimeout(timeout));
    };
    tryOnce();

    return () => {
      cancelled = true;
      controller?.abort();
      window.clearTimeout(waking);
      window.clearTimeout(retryTimer);
    };
  }, [client, attempt]);

  const retry = useCallback(() => {
    setState({ status: "connecting" });
    setAttempt((n) => n + 1);
  }, []);

  return { state, retry };
}
