import { Eye, EyeOff, KeyRound } from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import { GEMINI_KEY_RE, type GeminiKeyApi } from "../../hooks/useGeminiKey";
import type { ModelsState } from "../../hooks/useProviderModels";
import { cx } from "../../lib/cx";
import { plural } from "../../lib/format";
import { Button, Spinner } from "../ui";

interface Props {
  gemini: GeminiKeyApi;
  /** The server has its own key, so the user's key is optional */
  serverHasKey: boolean;
  /** Model list fetched with the user's key: doubles as a check that the key works */
  check: ModelsState;
  onRetryCheck: () => void;
}

export function GeminiKeyField({ gemini, serverHasKey, check, onRetryCheck }: Props) {
  const id = useId();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [remember, setRemember] = useState(gemini.remember);
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const showForm = editing || !gemini.key;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const key = draft.trim();
    if (!GEMINI_KEY_RE.test(key)) {
      setError("That doesn't look like a Gemini API key. They start with AQ. or AIza.");
      return;
    }
    gemini.save(key, remember);
    setDraft("");
    setVisible(false);
    setEditing(false);
    setError(null);
  };

  return (
    <div>
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-sm font-medium text-ink">
          Your Gemini API key
        </label>
        {!gemini.key && (
          <span className={cx("text-xs", serverHasKey ? "text-ink-faint" : "font-medium text-alert")}>
            {serverHasKey ? "Optional" : "Required"}
          </span>
        )}
      </div>

      {showForm ? (
        <form onSubmit={submit} className="mt-1.5">
          <div className="flex items-center rounded-md border border-rule bg-sheet focus-within:border-lamp-500">
            <KeyRound className="ml-2.5 size-4 shrink-0 text-ink-faint" aria-hidden />
            <input
              id={id}
              type={visible ? "text" : "password"}
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                setError(null);
              }}
              placeholder="AQ.… or AIza…"
              autoComplete="off"
              spellCheck={false}
              aria-invalid={Boolean(error)}
              aria-describedby={`${id}-help`}
              className="w-full min-w-0 bg-transparent px-2 py-1.5 text-sm text-ink outline-none placeholder:text-ink-faint"
            />
            <button
              type="button"
              onClick={() => setVisible((v) => !v)}
              aria-label={visible ? "Hide key" : "Show key"}
              title={visible ? "Hide key" : "Show key"}
              className="mr-1 inline-flex size-7 shrink-0 items-center justify-center rounded-sm text-ink-faint hover:text-ink"
            >
              {visible ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
            </button>
          </div>
          {error && (
            <p role="alert" className="mt-1 text-xs text-alert">
              {error}
            </p>
          )}
          <label className="mt-2 flex items-center gap-2 text-xs text-ink-soft">
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
              className="size-3.5 accent-lamp-700"
            />
            Remember on this device
          </label>
          <div className="mt-2.5 flex gap-2">
            <Button tone="primary" type="submit" disabled={!draft.trim()}>
              Use this key
            </Button>
            {gemini.key && (
              <Button
                onClick={() => {
                  setEditing(false);
                  setDraft("");
                  setError(null);
                }}
              >
                Cancel
              </Button>
            )}
          </div>
        </form>
      ) : (
        <div className="mt-1.5">
          <div className="flex items-center gap-2 rounded-md border border-rule bg-sheet px-2.5 py-1.5">
            <KeyRound className="size-4 shrink-0 text-lamp-700" aria-hidden />
            <span className="tabular min-w-0 flex-1 truncate text-sm text-ink">
              Key ending in {gemini.key!.slice(-4)}
            </span>
            <button
              type="button"
              onClick={() => {
                setRemember(gemini.remember);
                setEditing(true);
              }}
              className="rounded-sm px-1.5 text-xs font-medium text-ink-soft hover:text-ink"
            >
              Change
            </button>
            <button
              type="button"
              onClick={gemini.clear}
              className="rounded-sm px-1.5 text-xs font-medium text-alert hover:underline"
            >
              Remove
            </button>
          </div>
          <KeyCheck check={check} onRetry={onRetryCheck} />
        </div>
      )}

      <p id={`${id}-help`} className="mt-2 text-xs leading-relaxed text-ink-faint">
        {gemini.key
          ? gemini.remember
            ? "Saved in this browser until you remove it. "
            : "Kept for this tab only and forgotten when you close it. "
          : serverHasKey
            ? "Without one, answers use the server's key. "
            : "Answers need a key. "}
        Get a free key in{" "}
        <a
          href="https://aistudio.google.com/apikey"
          target="_blank"
          rel="noreferrer noopener"
          className="text-lamp-700 underline decoration-lamp-300 underline-offset-2"
        >
          Google AI Studio
        </a>
        . It's sent only with your questions to this DocuMind server, which passes it to Google
        and never stores or logs it.
      </p>
    </div>
  );
}

function KeyCheck({ check, onRetry }: { check: ModelsState; onRetry: () => void }) {
  if (check.status === "idle") return null;
  if (check.status === "loading") {
    return (
      <p className="mt-1.5 flex items-center gap-2 text-xs text-ink-faint">
        <Spinner className="size-3.5" /> Checking your key
      </p>
    );
  }
  if (check.status === "ready") {
    return (
      <p className="mt-1.5 text-xs text-lamp-700">
        Your key works. {plural(check.models.length, "model")} available.
      </p>
    );
  }
  return (
    <div role="alert" className="mt-1.5 rounded-md bg-alert-soft px-2.5 py-1.5 text-xs text-alert">
      {check.message}{" "}
      <button type="button" onClick={onRetry} className="font-medium underline-offset-2 hover:underline">
        Check again
      </button>
    </div>
  );
}
