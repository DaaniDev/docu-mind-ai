import { useCallback, useEffect, useMemo, useState } from "react";
import { ENABLED_PROVIDERS } from "../lib/providers";
import { readJson, writeJson } from "../lib/storage";
import type { ChunkingConfig, ProviderName, RetrievalMode, ServerConfig } from "../types/api";

/** What the user changed. Anything left undefined follows the server's defaults. */
export interface SettingsOverrides {
  provider?: ProviderName;
  model?: string;
  topK?: number;
  threshold?: number;
  mode?: RetrievalMode;
  rerank?: boolean;
  chunking?: ChunkingConfig;
}

export interface EffectiveSettings {
  provider: ProviderName;
  /** null = the provider's configured model */
  model: string | null;
  topK: number;
  threshold: number;
  mode: RetrievalMode;
  rerank: boolean;
  chunking: ChunkingConfig;
  developerMode: boolean;
}

const KEY = "documind.settings";
const DEV_KEY = "documind.developerMode";

/** A provider the UI shows and the server can run (Gemini also runs on the user's own key). */
export function isUsable(
  config: ServerConfig,
  name: ProviderName,
  enabled: readonly ProviderName[] = ENABLED_PROVIDERS,
): boolean {
  const status = config.providers.find((p) => p.name === name);
  if (!enabled.includes(name) || !status) return false;
  return status.configured || (name === "gemini" && config.user_api_keys);
}

export function resolveSettings(
  config: ServerConfig,
  o: SettingsOverrides,
  developerMode: boolean,
  ownGeminiKey = false,
  enabled: readonly ProviderName[] = ENABLED_PROVIDERS,
): EffectiveSettings {
  const usable = (name: ProviderName) => isUsable(config, name, enabled);
  const provider: ProviderName =
    o.provider && usable(o.provider)
      ? o.provider
      : usable(config.default_provider)
        ? config.default_provider
        : (enabled.find(usable) ?? enabled[0] ?? "gemini");
  // The server locks the model to protect its own key; with their own key users may choose.
  const canChooseModel = config.model_selection || (provider === "gemini" && ownGeminiKey);
  const chunking = o.chunking ?? {
    strategy: config.chunking.strategy,
    chunk_size: config.chunking.chunk_size,
    overlap: config.chunking.overlap,
  };
  return {
    provider,
    // A model chosen for one provider never leaks to another.
    model: canChooseModel && o.provider === provider && o.model ? o.model : null,
    topK: clamp(o.topK ?? config.retrieval.top_k, 1, config.retrieval.max_top_k),
    threshold: clamp(o.threshold ?? config.retrieval.threshold, 0, 1),
    mode: o.mode && config.retrieval.modes.includes(o.mode) ? o.mode : "semantic",
    rerank: config.retrieval.reranking && (o.rerank ?? false),
    chunking,
    developerMode,
  };
}

function clamp(n: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, n));
}

export function useSettings(config: ServerConfig | null, ownGeminiKey = false) {
  const [overrides, setOverrides] = useState<SettingsOverrides>(() => readJson(KEY, {}));
  const [developerMode, setDeveloperMode] = useState<boolean>(() => readJson(DEV_KEY, false));

  useEffect(() => writeJson(KEY, overrides), [overrides]);
  useEffect(() => writeJson(DEV_KEY, developerMode), [developerMode]);

  const settings = useMemo(
    () => (config ? resolveSettings(config, overrides, developerMode, ownGeminiKey) : null),
    [config, overrides, developerMode, ownGeminiKey],
  );

  const update = useCallback((patch: SettingsOverrides) => {
    setOverrides((prev) => {
      const next = { ...prev, ...patch };
      if (patch.provider && patch.provider !== prev.provider && !("model" in patch)) {
        delete next.model;
      }
      return next;
    });
  }, []);

  const reset = useCallback(() => setOverrides({}), []);

  return { settings, overrides, update, reset, developerMode, setDeveloperMode };
}
