import type { ProviderName } from "../types/api";

const ALL: readonly ProviderName[] = ["gemini", "ollama"];

export const PROVIDER_LABEL: Record<ProviderName, string> = { gemini: "Gemini", ollama: "Ollama" };

/**
 * Providers the UI offers, from VITE_PROVIDERS (comma-separated). Defaults to Gemini only:
 * Ollama is hidden for now. Set VITE_PROVIDERS=gemini,ollama to show it again.
 */
export function parseProviders(raw: string | undefined): ProviderName[] {
  const wanted = (raw || "gemini").split(",").map((s) => s.trim().toLowerCase());
  const list = ALL.filter((p) => wanted.includes(p));
  return list.length > 0 ? list : ["gemini"];
}

export const ENABLED_PROVIDERS = parseProviders(import.meta.env.VITE_PROVIDERS as string | undefined);
