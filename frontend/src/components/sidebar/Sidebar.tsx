import { cx } from "../../lib/cx";
import { FilePlus2, RotateCcw, X } from "lucide-react";
import { memo, useState } from "react";
import type { DocumentsApi } from "../../hooks/useDocuments";
import type { ServerConfig } from "../../types/api";
import { Brand } from "../Brand";
import { Button, IconButton, Notice, Spinner } from "../ui";
import { DocumentRow, UploadRow } from "./DocumentRow";

interface Props {
  config: ServerConfig;
  docs: DocumentsApi;
  onAddFiles: () => void;
  onNewSession: () => void;
  onClose?: () => void;
}

export const Sidebar = memo(function Sidebar({
  config,
  docs,
  onAddFiles,
  onNewSession,
  onClose,
}: Props) {
  const [confirmingReset, setConfirmingReset] = useState(false);
  const used = docs.documents.length;
  const max = config.max_files_per_session;
  const full = used >= max;
  const types = config.allowed_extensions.map((e) => e.slice(1).toUpperCase()).join(", ");
  const readyCount = docs.ready.length;
  const inScope = docs.ready.filter((d) => !docs.excluded.has(d.id)).length;

  return (
    <aside className="flex h-full w-full flex-col bg-lamp-900 text-lamp-100">
      <div className="flex items-center justify-between px-5 pt-5 pb-4">
        <Brand />
        {onClose && (
          <IconButton
            label="Close sidebar"
            onClick={onClose}
            className="text-lamp-200 hover:bg-lamp-800 hover:text-sheet"
          >
            <X className="size-4" />
          </IconButton>
        )}
      </div>

      <section aria-labelledby="docs-heading" className="flex min-h-0 flex-1 flex-col px-3">
        <div className="flex items-baseline justify-between px-2 pb-2">
          <h2 id="docs-heading" className="text-sm font-semibold text-sheet">
            Documents
          </h2>
          <span className="tabular text-xs text-lamp-300">
            {used} of {max}
          </span>
        </div>

        <button
          type="button"
          disabled={full}
          onClick={onAddFiles}
          className={cx(
            "group mx-1 flex items-center gap-3 rounded-md border border-dashed px-3 py-3 text-left",
            "border-lamp-500 transition-colors enabled:hover:border-lamp-300 enabled:hover:bg-lamp-800",
            "disabled:cursor-not-allowed disabled:opacity-50",
          )}
        >
          <FilePlus2 className="size-5 shrink-0 text-mark" aria-hidden />
          <span className="min-w-0">
            <span className="block text-sm font-medium text-sheet">
              {full ? "File limit reached" : "Add files"}
            </span>
            <span className="block text-xs text-lamp-300">
              {full
                ? "Remove a file to add another"
                : `${types} up to ${config.max_upload_mb} MB, or drop them anywhere`}
            </span>
          </span>
        </button>

        <div className="mt-3 min-h-0 flex-1 overflow-y-auto pb-3">
          {docs.actionError && (
            <div className="mx-1 mb-2">
              <Notice tone="error">{docs.actionError}</Notice>
            </div>
          )}
          {docs.load.status === "loading" && (
            <p className="flex items-center gap-2 px-2 py-2 text-sm text-lamp-300">
              <Spinner /> Loading documents
            </p>
          )}
          {docs.load.status === "error" && (
            <div className="mx-1 rounded-md bg-lamp-800 px-3 py-2 text-sm text-lamp-100">
              <p>Couldn't load your documents. {docs.load.message}</p>
              <button
                type="button"
                onClick={() => void docs.refresh()}
                className="mt-1 text-sm font-medium text-mark underline-offset-2 hover:underline"
              >
                Try again
              </button>
            </div>
          )}

          <ul className="space-y-0.5">
            {docs.documents.map((d) => (
              <DocumentRow
                key={d.id}
                doc={d}
                included={!docs.excluded.has(d.id)}
                deleting={docs.deleting.has(d.id)}
                onToggle={() => docs.toggleScope(d.id)}
                onDelete={() => void docs.remove(d.id)}
              />
            ))}
            {docs.uploads.map((u) => (
              <UploadRow
                key={u.key}
                item={u}
                onCancel={() => docs.cancelUpload(u.key)}
                onDismiss={() => docs.dismissUpload(u.key)}
              />
            ))}
          </ul>

          {docs.load.status === "ready" && used === 0 && docs.uploads.length === 0 && (
            <p className="px-2 pt-2 text-xs leading-relaxed text-lamp-300">
              Files you add are split into passages and indexed for this session only. PDFs can
              have up to {config.max_pdf_pages.toLocaleString()} pages.
            </p>
          )}
          {readyCount > 1 && (
            <p className="px-2 pt-3 text-xs text-lamp-300">
              {inScope === readyCount
                ? "Answers draw on all documents. Untick one to leave it out."
                : `Answers draw on ${inScope} of ${readyCount} documents.`}
            </p>
          )}
        </div>
      </section>

      <footer className="border-t border-lamp-800 px-5 py-4 text-xs text-lamp-300">
        {confirmingReset ? (
          <div>
            <p className="text-lamp-100">
              Start over with an empty library and chat? Your current files stay on the server
              until it clears old sessions.
            </p>
            <div className="mt-2 flex gap-2">
              <Button
                tone="primary"
                className="bg-mark! text-lamp-950! hover:bg-mark-soft!"
                onClick={() => {
                  setConfirmingReset(false);
                  onNewSession();
                }}
              >
                Start new session
              </Button>
              <Button
                className="text-lamp-200 hover:bg-lamp-800 hover:text-sheet"
                onClick={() => setConfirmingReset(false)}
              >
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-between gap-2">
            <span>
              {config.environment === "cloud"
                ? "Demo server. Files may be cleared when it restarts."
                : "Running locally"}
            </span>
            <button
              type="button"
              onClick={() => setConfirmingReset(true)}
              className="inline-flex shrink-0 items-center gap-1 rounded-sm text-lamp-200 hover:text-sheet"
            >
              <RotateCcw className="size-3.5" aria-hidden /> New session
            </button>
          </div>
        )}
      </footer>
    </aside>
  );
});
