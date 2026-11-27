import { useEffect, useState } from "react";
import { type ApiClient, isAbort, messageOf } from "../lib/api";
import type { ProviderName } from "../types/api";

export type ModelsState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "ready"; models: string[]; defaultModel: string }
  | { status: "error"; message: string };

/**
 * Lists the models a provider can serve. Only fetched while `enabled` (the settings tab is
 * open). With the user's own Gemini key this doubles as a check that the key works.
 */
export function useProviderModels(
  client: ApiClient,
  provider: ProviderName,
  enabled: boolean,
  geminiKey: string | null = null,
) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ key: string; state: ModelsState } | null>(null);
  const key = `${provider}:${attempt}:${geminiKey ?? ""}`;

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    client
      .providerModels(provider, { signal: controller.signal, geminiKey })
      .then((r) =>
        setResult({
          key,
          state: { status: "ready", models: r.models, defaultModel: r.default_model },
        }),
      )
      .catch((exc: unknown) => {
        if (!isAbort(exc)) setResult({ key, state: { status: "error", message: messageOf(exc) } });
      });
    return () => controller.abort();
  }, [client, provider, enabled, key, geminiKey]);

  const state: ModelsState =
    result?.key === key ? result.state : enabled ? { status: "loading" } : { status: "idle" };
  return { state, retry: () => setAttempt((n) => n + 1) };
}
