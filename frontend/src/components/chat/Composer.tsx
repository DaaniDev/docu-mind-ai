import { cx } from "../../lib/cx";
import { ArrowUp, Square } from "lucide-react";
import {
  type FormEvent,
  type KeyboardEvent,
  type Ref,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
} from "react";


export interface ComposerHandle {
  focus: () => void;
  fill: (text: string) => void;
}

interface Props {
  busy: boolean;
  disabledReason: string | null;
  scopeLabel: string;
  modelLabel: string;
  onSend: (text: string) => void;
  onStop: () => void;
  onOpenSettings: () => void;
  ref?: Ref<ComposerHandle>;
}

const MAX_CHARS = 2000; // backend ChatRequest.question max_length

export function Composer({
  busy,
  disabledReason,
  scopeLabel,
  modelLabel,
  onSend,
  onStop,
  onOpenSettings,
  ref,
}: Props) {
  const [text, setText] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);

  // Grow with the text up to max-h-48, then scroll.
  useLayoutEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [text]);

  useImperativeHandle(ref, () => ({
    focus: () => area.current?.focus(),
    fill: (t: string) => {
      setText(t);
      requestAnimationFrame(() => {
        area.current?.focus();
        area.current?.setSelectionRange(t.length, t.length);
      });
    },
  }));

  const canSend = !busy && !disabledReason && text.trim().length > 0;

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (!canSend) return;
    onSend(text);
    setText("");
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <form onSubmit={submit} className="mx-auto w-full max-w-[46rem]">
      <div
        className={cx(
          "rounded-lg border bg-sheet transition-colors",
          "border-rule-strong focus-within:border-lamp-500 focus-within:shadow-[0_0_0_3px_var(--color-lamp-100)]",
        )}
      >
        <label htmlFor="question" className="sr-only">
          Ask a question about your documents
        </label>
        <textarea
          id="question"
          ref={area}
          value={text}
          maxLength={MAX_CHARS}
          rows={1}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={disabledReason ?? "Ask a question about your documents"}
          disabled={Boolean(disabledReason) && !busy}
          className="block max-h-48 min-h-12 w-full resize-none bg-transparent px-4 pt-3 pb-1 text-base text-ink outline-none placeholder:text-ink-faint disabled:cursor-not-allowed"
        />
        <div className="flex items-center justify-between gap-2 px-2 pb-2">
          <button
            type="button"
            onClick={onOpenSettings}
            className="min-w-0 truncate rounded-sm px-2 py-1 text-left text-xs text-ink-faint hover:bg-lamp-100 hover:text-ink-soft"
            title="Change model and retrieval settings"
          >
            <span className="text-ink-soft">{modelLabel}</span>
            <span className="hidden sm:inline">, {scopeLabel}</span>
          </button>
          {busy ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Stop generating"
              title="Stop generating"
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-ink text-sheet hover:bg-ink-soft"
            >
              <Square className="size-3.5 fill-current" aria-hidden />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!canSend}
              aria-label="Send question"
              title="Send (Enter)"
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-lamp-900 text-sheet hover:bg-lamp-800 disabled:bg-rule-strong disabled:text-sheet"
            >
              <ArrowUp className="size-4" aria-hidden />
            </button>
          )}
        </div>
      </div>
      <p className="mt-1.5 px-1 text-center text-2xs text-ink-faint">
        Answers come only from your documents. Check the cited passages before relying on them.
      </p>
    </form>
  );
}
