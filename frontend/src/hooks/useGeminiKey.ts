import { useCallback, useState } from "react";
import { readText, removeText, writeText } from "../lib/storage";

const STORAGE_KEY = "documind.geminiKey";

interface StoredKey {
  key: string | null;
  remember: boolean;
}

function load(): StoredKey {
  const remembered = readText(STORAGE_KEY, "local");
  if (remembered) return { key: remembered, remember: true };
  return { key: readText(STORAGE_KEY, "session"), remember: false };
}

function forget() {
  removeText(STORAGE_KEY, "local");
  removeText(STORAGE_KEY, "session");
}

/**
 * The user's own Gemini API key. Kept for this tab only (sessionStorage) unless they choose
 * to remember it on this device (localStorage). It is sent only with chat and model-list
 * requests, in the X-Gemini-Key header.
 */
export function useGeminiKey() {
  const [state, setState] = useState<StoredKey>(load);

  const save = useCallback((key: string, remember: boolean) => {
    forget();
    writeText(STORAGE_KEY, key, remember ? "local" : "session");
    setState({ key, remember });
  }, []);

  const clear = useCallback(() => {
    forget();
    setState({ key: null, remember: false });
  }, []);

  return { key: state.key, remember: state.remember, save, clear };
}

export type GeminiKeyApi = ReturnType<typeof useGeminiKey>;

/**
 * Same shape the server accepts (backend/app/api/deps.py GEMINI_KEY_RE): standard keys
 * ("AIza...") and the newer auth keys ("AQ.Ab...") that AI Studio issues by default.
 */
export const GEMINI_KEY_RE = /^[A-Za-z0-9._-]{20,300}$/;
