import { cx } from "../../lib/cx";
import { Check, Trash2, X } from "lucide-react";
import { useState } from "react";
import type { UploadItem } from "../../hooks/useDocuments";
import { formatBytes, plural, waitingLabel } from "../../lib/format";
import type { DocumentInfo } from "../../types/api";
import { IconButton, Spinner } from "../ui";

export function DocumentRow({
  doc,
  included,
  deleting,
  onToggle,
  onDelete,
}: {
  doc: DocumentInfo;
  included: boolean;
  deleting: boolean;
  onToggle: () => void;
  onDelete: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const pages = doc.file_type === "pdf" ? `${plural(doc.page_count, "page")}, ` : "";
  const meta = `${pages}${plural(doc.chunk_count, "passage")}, ${formatBytes(doc.size_bytes)}`;

  if (confirming) {
    return (
      <li className="rounded-md bg-lamp-800 px-2 py-2">
        <p className="truncate px-1 text-sm text-sheet">Remove {doc.filename}?</p>
        <p className="px-1 text-xs text-lamp-300">Its passages are deleted from the index.</p>
        <div className="mt-1.5 flex gap-1">
          <button
            type="button"
            onClick={() => {
              setConfirming(false);
              onDelete();
            }}
            className="rounded-sm bg-alert px-2 py-1 text-xs font-medium text-sheet hover:bg-alert/85"
          >
            Remove
          </button>
          <button
            type="button"
            onClick={() => setConfirming(false)}
            className="rounded-sm px-2 py-1 text-xs text-lamp-200 hover:text-sheet"
          >
            Keep
          </button>
        </div>
      </li>
    );
  }

  if (doc.status !== "ready") {
    const failed = doc.status === "failed";
    const pct = Math.round(doc.progress * 100);
    return (
      <li
        className={cx("rounded-md px-2 py-1.5", failed ? "bg-alert/20" : "bg-lamp-800/60", deleting && "opacity-50")}
        aria-live="polite"
      >
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm text-sheet" title={doc.filename}>
              {doc.filename}
            </p>
            <p className={cx("text-xs", failed ? "text-[#f3b9ab]" : "tabular text-lamp-300")}>
              {failed
                ? doc.error ?? "Indexing failed."
                : doc.queue_position > 0
                  ? waitingLabel(doc.queue_position)
                  : doc.chunk_count === 0
                    ? "Reading the file"
                  : `Indexing ${pct}% of ${plural(doc.chunk_count, "passage")}`}
            </p>
          </div>
          {deleting ? (
            <Spinner className="mt-1 size-4 text-lamp-300" />
          ) : (
            <IconButton
              label={failed ? `Remove ${doc.filename}` : `Stop indexing ${doc.filename}`}
              onClick={onDelete}
              className="size-7 text-lamp-300 hover:bg-lamp-700 hover:text-sheet"
            >
              {failed ? <Trash2 className="size-3.5" /> : <X className="size-3.5" />}
            </IconButton>
          )}
        </div>
        {!failed && doc.chunk_count === 0 && doc.queue_position === 0 && (
          <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-lamp-950/60">
            <div className="h-full w-2/5 animate-indeterminate rounded-full bg-mark" />
          </div>
        )}
        {!failed && doc.chunk_count > 0 && doc.queue_position === 0 && (
          <div
            className="mt-1.5 h-1 overflow-hidden rounded-full bg-lamp-950/60"
            role="progressbar"
            aria-label={`Indexing ${doc.filename}`}
            aria-valuenow={pct}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div
              className="h-full rounded-full bg-mark transition-[width] duration-500"
              style={{ width: `${Math.max(pct, 3)}%` }}
            />
          </div>
        )}
      </li>
    );
  }

  return (
    <li
      className={cx(
        "group flex items-start gap-2 rounded-md px-2 py-1.5 transition-colors hover:bg-lamp-800",
        deleting && "opacity-50",
      )}
    >
      <button
        type="button"
        role="checkbox"
        aria-checked={included}
        aria-label={`Use ${doc.filename} in answers`}
        title={included ? "Used in answers" : "Left out of answers"}
        onClick={onToggle}
        className={cx(
          "mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-sm border transition-colors",
          included ? "border-mark bg-mark text-lamp-950" : "border-lamp-500 text-transparent",
        )}
      >
        <Check className="size-3.5" strokeWidth={3} aria-hidden />
      </button>
      <div className="min-w-0 flex-1">
        <p
          className={cx("truncate text-sm", included ? "text-sheet" : "text-lamp-300")}
          title={doc.filename}
        >
          {doc.filename}
        </p>
        <p className="tabular truncate text-xs text-lamp-300">{meta}</p>
      </div>
      {deleting ? (
        <Spinner className="mt-1 size-4 text-lamp-300" />
      ) : (
        <IconButton
          label={`Remove ${doc.filename}`}
          onClick={() => setConfirming(true)}
          className="size-7 text-lamp-300 opacity-100 hover:bg-lamp-700 hover:text-sheet md:opacity-0 md:group-focus-within:opacity-100 md:group-hover:opacity-100"
        >
          <Trash2 className="size-3.5" />
        </IconButton>
      )}
    </li>
  );
}

export function UploadRow({
  item,
  onCancel,
  onDismiss,
}: {
  item: UploadItem;
  onCancel: () => void;
  onDismiss: () => void;
}) {
  const failed = item.phase === "failed";
  const status =
    item.phase === "queued"
      ? "Waiting"
      : item.phase === "uploading"
        ? `Uploading ${Math.round(item.progress * 100)}%`
        : item.phase === "reading"
          ? "Reading the file"
          : item.error;

  return (
    <li
      className={cx("rounded-md px-2 py-1.5", failed ? "bg-alert/20" : "bg-lamp-800/60")}
      aria-live="polite"
    >
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm text-sheet" title={item.filename}>
            {item.filename}
          </p>
          <p className={cx("text-xs", failed ? "text-[#f3b9ab]" : "text-lamp-300")}>{status}</p>
        </div>
        <IconButton
          label={failed ? "Dismiss" : `Cancel upload of ${item.filename}`}
          onClick={failed ? onDismiss : onCancel}
          className="size-7 text-lamp-300 hover:bg-lamp-700 hover:text-sheet"
        >
          <X className="size-3.5" />
        </IconButton>
      </div>
      {!failed && (
        <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-lamp-950/60">
          {item.phase === "reading" ? (
            <div className="h-full w-2/5 animate-indeterminate rounded-full bg-mark" />
          ) : (
            <div
              className="h-full rounded-full bg-mark transition-[width] duration-200"
              style={{ width: `${Math.max(item.progress * 100, item.phase === "queued" ? 0 : 3)}%` }}
            />
          )}
        </div>
      )}
    </li>
  );
}
