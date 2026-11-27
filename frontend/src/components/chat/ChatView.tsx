import { cx } from "../../lib/cx";
import { KeyRound, Menu, PanelRight, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { AssistantMessage, Message, UserMessage } from "../../hooks/useChat";
import type { DocumentInfo } from "../../types/api";
import { Button, IconButton } from "../ui";
import { Composer, type ComposerHandle } from "./Composer";
import { EmptyLibrary, IndexingState, StarterQuestions } from "./EmptyStates";
import { Exchange } from "./Exchange";

interface Props {
  messages: Message[];
  busy: boolean;
  /** Documents that are fully indexed and can be searched */
  documents: DocumentInfo[];
  /** Documents still being indexed in the background */
  indexing: DocumentInfo[];
  scopeCount: number;
  documentsLoading: boolean;
  modelLabel: string;
  developerMode: boolean;
  inspectedId: string | null;
  maxUploadMb: number;
  allowedTypes: string;
  onSend: (text: string) => void;
  onStop: () => void;
  onClear: () => void;
  onInspect: (id: string) => void;
  onOpenSidebar: () => void;
  onOpenPanel: () => void;
  onAddFiles: () => void;
  onToggleDeveloper: () => void;
  /** Questions can't be answered right now (e.g. no Gemini key); shown above the composer */
  blockedReason: string | null;
  onFixBlocked?: () => void;
}

interface Pair {
  question: UserMessage;
  answer: AssistantMessage;
}

function pairs(messages: Message[]): Pair[] {
  const out: Pair[] = [];
  for (let i = 0; i < messages.length - 1; i++) {
    const q = messages[i];
    const a = messages[i + 1];
    if (q?.role === "user" && a?.role === "assistant") out.push({ question: q, answer: a });
  }
  return out;
}

export function ChatView(props: Props) {
  const { messages, busy, documents, scopeCount } = props;
  const composer = useRef<ComposerHandle>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const [confirmClear, setConfirmClear] = useState(false);
  const exchanges = pairs(messages);
  const hasDocs = documents.length > 0;

  // Follow the streaming answer unless the reader scrolled up to look at something.
  useEffect(() => {
    const el = scroller.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  const onScroll = () => {
    const el = scroller.current;
    if (el) pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  };

  const disabledReason = !hasDocs
    ? props.documentsLoading
      ? "Loading your documents"
      : props.indexing.length > 0
        ? "Your document is still being indexed"
        : "Add a document to ask questions"
    : props.blockedReason
      ? props.blockedReason
      : scopeCount === 0
        ? "Tick at least one document to search"
        : null;

  const scopeLabel = !hasDocs
    ? "no documents yet"
    : scopeCount === documents.length
      ? `searching ${documents.length === 1 ? "1 document" : `all ${documents.length} documents`}`
      : `searching ${scopeCount} of ${documents.length} documents`;

  const lastAnswer = exchanges.at(-1)?.answer;

  return (
    <div className="flex h-full min-w-0 flex-col">
      <header className="flex h-14 shrink-0 items-center gap-2 border-b border-rule px-3 sm:px-5">
        <IconButton label="Open documents" onClick={props.onOpenSidebar} className="text-ink-soft hover:bg-lamp-100 lg:hidden">
          <Menu className="size-5" />
        </IconButton>
        <h1 className="min-w-0 flex-1 truncate text-base font-semibold text-ink">
          {hasDocs ? "Ask your documents" : "Get started"}
        </h1>

        {confirmClear ? (
          <div className="flex items-center gap-1">
            <span className="hidden text-sm text-ink-soft sm:inline">Clear this conversation?</span>
            <Button
              tone="danger"
              onClick={() => {
                props.onClear();
                setConfirmClear(false);
              }}
            >
              Clear
            </Button>
            <Button onClick={() => setConfirmClear(false)}>Cancel</Button>
          </div>
        ) : (
          <>
            <button
              type="button"
              role="switch"
              aria-checked={props.developerMode}
              onClick={props.onToggleDeveloper}
              className={cx(
                "hidden items-center gap-2 rounded-md px-2.5 py-1.5 text-sm sm:inline-flex",
                props.developerMode ? "bg-lamp-100 text-lamp-900" : "text-ink-soft hover:bg-lamp-100",
              )}
            >
              <span
                aria-hidden
                className={cx(
                  "relative h-3.5 w-6 rounded-full transition-colors",
                  props.developerMode ? "bg-lamp-700" : "bg-rule-strong",
                )}
              >
                <span
                  className={cx(
                    "absolute top-0.5 size-2.5 rounded-full bg-sheet transition-transform",
                    props.developerMode ? "translate-x-3" : "translate-x-0.5",
                  )}
                />
              </span>
              Developer mode
            </button>
            <Button
              onClick={() => setConfirmClear(true)}
              disabled={messages.length === 0}
              title="Clear chat"
              className="px-2 sm:px-3"
            >
              <Trash2 className="size-4" aria-hidden />
              <span className="hidden sm:inline">Clear chat</span>
            </Button>
            <IconButton label="Settings and inspector" onClick={props.onOpenPanel} className="text-ink-soft hover:bg-lamp-100 xl:hidden">
              <PanelRight className="size-5" />
            </IconButton>
          </>
        )}
      </header>

      <div ref={scroller} onScroll={onScroll} className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[46rem] px-5 sm:px-8">
          {exchanges.length === 0 ? (
            hasDocs ? (
              <StarterQuestions documents={documents} onPick={(q) => composer.current?.fill(q)} />
            ) : props.indexing.length > 0 ? (
              <IndexingState documents={props.indexing} />
            ) : (
              !props.documentsLoading && (
                <EmptyLibrary
                  maxUploadMb={props.maxUploadMb}
                  allowedTypes={props.allowedTypes}
                  onAddFiles={props.onAddFiles}
                />
              )
            )
          ) : (
            <div className="pt-6 pb-10">
              {exchanges.map(({ question, answer }) => (
                <Exchange
                  key={answer.id}
                  question={question}
                  answer={answer}
                  hasDocuments={hasDocs}
                  developerMode={props.developerMode}
                  inspected={props.inspectedId === answer.id}
                  onInspect={props.onInspect}
                  onRetry={props.onSend}
                  canRetry={!busy && answer === lastAnswer && !disabledReason}
                />
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="shrink-0 px-3 pt-2 pb-3 sm:px-5">
        {props.blockedReason && (
          <div
            role="status"
            className="mx-auto mb-2 flex w-full max-w-[46rem] items-center gap-3 rounded-md bg-mark-soft/70 px-3 py-2 text-sm text-ink"
          >
            <KeyRound className="size-4 shrink-0 text-mark-deep" aria-hidden />
            <span className="min-w-0 flex-1">{props.blockedReason}.</span>
            {props.onFixBlocked && (
              <Button tone="primary" onClick={props.onFixBlocked} className="shrink-0 py-1">
                Add key
              </Button>
            )}
          </div>
        )}
        <Composer
          ref={composer}
          busy={busy}
          disabledReason={disabledReason}
          scopeLabel={scopeLabel}
          modelLabel={props.modelLabel}
          onSend={props.onSend}
          onStop={props.onStop}
          onOpenSettings={props.onOpenPanel}
        />
      </div>
    </div>
  );
}
