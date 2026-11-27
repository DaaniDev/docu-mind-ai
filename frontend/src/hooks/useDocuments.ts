import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { type ApiClient, isAbort, messageOf } from "../lib/api";
import { extensionOf, formatBytes } from "../lib/format";
import { readJson, writeJson } from "../lib/storage";
import type { ChunkingConfig, DocumentInfo, ServerConfig } from "../types/api";

export interface UploadItem {
  key: string;
  filename: string;
  size: number;
  /** "reading": bytes sent, the server is extracting text before it starts indexing */
  phase: "queued" | "uploading" | "reading" | "failed";
  progress: number; // 0..1 of bytes sent
  error?: string;
}

type LoadState = { status: "loading" } | { status: "ready" } | { status: "error"; message: string };

const POLL_MS = 3000;

/** Pure check used before any bytes are sent. Returns an error message or null. */
export function validateFile(file: File, config: ServerConfig, slotsLeft: number): string | null {
  const ext = extensionOf(file.name);
  if (!config.allowed_extensions.includes(ext)) {
    const list = config.allowed_extensions.map((e) => e.slice(1).toUpperCase()).join(", ");
    return `Only ${list} files are supported.`;
  }
  if (file.size === 0) return "This file is empty.";
  if (file.size > config.max_upload_mb * 1024 * 1024) {
    return `This file is ${formatBytes(file.size)}. The limit is ${config.max_upload_mb} MB.`;
  }
  if (slotsLeft <= 0) {
    return `You can keep up to ${config.max_files_per_session} files. Remove one to add another.`;
  }
  return null;
}

export function useDocuments(client: ApiClient, config: ServerConfig | null, sessionId: string) {
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [load, setLoad] = useState<LoadState>({ status: "loading" });
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [deleting, setDeleting] = useState<Set<string>>(new Set());
  const [actionError, setActionError] = useState<string | null>(null);
  const scopeKey = `documind.excluded.${sessionId}`;
  const [excluded, setExcluded] = useState<Set<string>>(
    () => new Set(readJson<string[]>(scopeKey, [])),
  );
  const queue = useRef<Promise<void>>(Promise.resolve());
  const controllers = useRef(new Map<string, AbortController>());

  useEffect(() => writeJson(scopeKey, [...excluded]), [scopeKey, excluded]);

  // While anything is indexing in the background, refresh progress every few seconds.
  // (3 s keeps a free tier's per-IP request limit far away.)
  const indexing = documents.some((d) => d.status === "indexing");
  useEffect(() => {
    if (!indexing) return;
    let live = true;
    const timer = window.setInterval(() => {
      client
        .listDocuments()
        .then((list) => {
          if (live) setDocuments(list.documents);
        })
        .catch(() => {
          // transient: the next tick retries
        });
    }, POLL_MS);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [client, indexing]);

  const refresh = useCallback(async () => {
    try {
      const list = await client.listDocuments();
      setDocuments(list.documents);
      setLoad({ status: "ready" });
    } catch (exc) {
      setLoad({ status: "error", message: messageOf(exc) });
    }
  }, [client]);

  useEffect(() => {
    if (!config) return;
    let live = true;
    client
      .listDocuments()
      .then((list) => {
        if (!live) return;
        setDocuments(list.documents);
        setLoad({ status: "ready" });
      })
      .catch((exc: unknown) => {
        if (live) setLoad({ status: "error", message: messageOf(exc) });
      });
    return () => {
      live = false;
    };
  }, [client, config]);

  const patchUpload = (key: string, patch: Partial<UploadItem>) =>
    setUploads((items) => items.map((u) => (u.key === key ? { ...u, ...patch } : u)));

  const upload = useCallback(
    (files: File[], chunking: ChunkingConfig) => {
      if (!config) return;
      setActionError(null);
      const inFlight = uploads.filter((u) => u.phase !== "failed").length;
      let slots = config.max_files_per_session - documents.length - inFlight;
      const accepted: { file: File; item: UploadItem }[] = [];
      const rejected: UploadItem[] = [];

      for (const file of files) {
        const key = `${file.name}-${file.size}-${crypto.getRandomValues(new Uint32Array(1))[0]}`;
        const base = { key, filename: file.name, size: file.size, progress: 0 };
        const problem = validateFile(file, config, slots);
        if (problem) {
          rejected.push({ ...base, phase: "failed", error: problem });
        } else {
          slots -= 1;
          accepted.push({ file, item: { ...base, phase: "queued" } });
        }
      }
      setUploads((items) => [...items, ...rejected, ...accepted.map((a) => a.item)]);

      // Uploads run one at a time: the server's per-session quota check is not atomic.
      for (const { file, item } of accepted) {
        queue.current = queue.current.then(async () => {
          const controller = new AbortController();
          controllers.current.set(item.key, controller);
          patchUpload(item.key, { phase: "uploading" });
          try {
            const doc = await client.uploadDocument(
              file,
              chunking,
              {
                onProgress: (progress) => patchUpload(item.key, { progress }),
                onIndexing: () => patchUpload(item.key, { phase: "reading" }),
              },
              controller.signal,
            );
            setDocuments((docs) => [...docs.filter((d) => d.id !== doc.id), doc]);
            setUploads((items) => items.filter((u) => u.key !== item.key));
          } catch (exc) {
            if (isAbort(exc)) {
              setUploads((items) => items.filter((u) => u.key !== item.key));
            } else {
              patchUpload(item.key, { phase: "failed", error: messageOf(exc) });
            }
          } finally {
            controllers.current.delete(item.key);
          }
        });
      }
    },
    [client, config, documents.length, uploads],
  );

  const cancelUpload = useCallback((key: string) => {
    const controller = controllers.current.get(key);
    if (controller) controller.abort();
    else setUploads((items) => items.filter((u) => u.key !== key));
  }, []);

  const dismissUpload = useCallback((key: string) => {
    setUploads((items) => items.filter((u) => u.key !== key));
  }, []);

  const remove = useCallback(
    async (id: string) => {
      setActionError(null);
      setDeleting((s) => new Set(s).add(id));
      try {
        await client.deleteDocument(id);
        setDocuments((docs) => docs.filter((d) => d.id !== id));
        setExcluded((s) => {
          const next = new Set(s);
          next.delete(id);
          return next;
        });
      } catch (exc) {
        setActionError(messageOf(exc));
      } finally {
        setDeleting((s) => {
          const next = new Set(s);
          next.delete(id);
          return next;
        });
      }
    },
    [client],
  );

  const toggleScope = useCallback((id: string) => {
    setExcluded((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  /** Only fully indexed documents can be searched. */
  const ready = useMemo(() => documents.filter((d) => d.status === "ready"), [documents]);

  /** Document IDs to search, or undefined to search everything that's ready. */
  const scope = useMemo(() => {
    const included = ready.filter((d) => !excluded.has(d.id)).map((d) => d.id);
    return included.length === ready.length ? undefined : included;
  }, [ready, excluded]);

  // Stable identity while nothing changed, so memoized consumers skip re-rendering
  // during streaming answers.
  return useMemo(
    () => ({
      documents,
      ready,
      load,
      uploads,
      deleting,
      actionError,
      excluded,
      scope,
      refresh,
      upload,
      cancelUpload,
      dismissUpload,
      remove,
      toggleScope,
    }),
    [
      documents,
      ready,
      load,
      uploads,
      deleting,
      actionError,
      excluded,
      scope,
      refresh,
      upload,
      cancelUpload,
      dismissUpload,
      remove,
      toggleScope,
    ],
  );
}

export type DocumentsApi = ReturnType<typeof useDocuments>;
