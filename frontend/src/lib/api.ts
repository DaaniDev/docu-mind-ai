import type {
  ChatRequest,
  ChatResponse,
  ChunkingConfig,
  DocumentInfo,
  DocumentList,
  HealthResponse,
  IndexStats,
  ProviderModels,
  ProviderName,
  ServerConfig,
  StreamEvent,
} from "../types/api";
import { SseParser } from "./sse";

const RAW_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
/** Empty in development (Vite proxies /api). Set VITE_API_BASE_URL for hosted builds. */
export const API_BASE = RAW_BASE.replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

const NETWORK_MESSAGE =
  "Can't reach the DocuMind server. Check that the backend is running and try again.";

/** Turns either error shape the backend can send into a readable message. */
export function errorFromBody(status: number, body: unknown): ApiError {
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    // App errors: {"error": {"code", "message"}}
    const err = b.error as { code?: unknown; message?: unknown } | undefined;
    if (err && typeof err.message === "string") {
      return new ApiError(status, typeof err.code === "string" ? err.code : "error", err.message);
    }
    // FastAPI request validation: {"detail": [{"loc": [...], "msg": "..."}]} or {"detail": "..."}
    if (typeof b.detail === "string") return new ApiError(status, "error", b.detail);
    if (Array.isArray(b.detail) && b.detail.length > 0) {
      const first = b.detail[0] as { loc?: unknown[]; msg?: string };
      const field = Array.isArray(first.loc) ? first.loc.filter((p) => p !== "body").join(".") : "";
      const msg = first.msg ?? "Invalid request";
      return new ApiError(status, "validation_failed", field ? `${field}: ${msg}` : msg);
    }
  }
  if (status === 502 || status === 503 || status === 504) {
    // Non-JSON gateway errors come from a proxy in front of the API, not from FastAPI itself.
    return new ApiError(
      status,
      "unreachable",
      import.meta.env.DEV
        ? "The dev server can't reach the API on port 8000. Check that uvicorn is still running in the backend terminal, and look for 'http proxy error' in the frontend terminal."
        : "The DocuMind server isn't responding. It may still be starting up, so try again in a moment.",
    );
  }
  return new ApiError(status, "http_error", `The server responded with status ${status}.`);
}

async function readError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // non-JSON error page (e.g. a proxy or host error)
  }
  return errorFromBody(response.status, body);
}

/** Per-call options. `geminiKey` is the user's own key, sent only where it's needed. */
export interface CallOptions {
  signal?: AbortSignal;
  geminiKey?: string | null;
}

const keyHeader = (key: string | null | undefined): Record<string, string> =>
  key ? { "X-Gemini-Key": key } : {};

export interface ApiClientOptions {
  sessionId: string;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

export class ApiClient {
  private readonly base: string;
  private readonly fetchImpl: typeof fetch;
  private session: string;

  constructor({ sessionId, baseUrl = API_BASE, fetchImpl }: ApiClientOptions) {
    this.session = sessionId;
    this.base = baseUrl;
    this.fetchImpl = fetchImpl ?? ((...args) => fetch(...args));
  }

  get sessionId(): string {
    return this.session;
  }

  /** Starting a new session keeps the same client; every later request uses the new ID. */
  switchSession(id: string): void {
    this.session = id;
  }

  private headers(extra?: Record<string, string>): Record<string, string> {
    return { "X-Session-ID": this.sessionId, ...extra };
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    let response: Response;
    try {
      response = await this.fetchImpl(`${this.base}${path}`, {
        ...init,
        headers: this.headers(init.headers as Record<string, string> | undefined),
      });
    } catch (exc) {
      if (exc instanceof DOMException && exc.name === "AbortError") throw exc;
      throw new ApiError(0, "network_error", NETWORK_MESSAGE);
    }
    if (!response.ok) throw await readError(response);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  health(signal?: AbortSignal) {
    return this.request<HealthResponse>("/api/health", { signal });
  }

  config(signal?: AbortSignal) {
    return this.request<ServerConfig>("/api/config", { signal });
  }

  listDocuments() {
    return this.request<DocumentList>("/api/documents");
  }

  deleteDocument(id: string) {
    return this.request<void>(`/api/documents/${encodeURIComponent(id)}`, { method: "DELETE" });
  }

  indexStats() {
    return this.request<IndexStats>("/api/index/stats");
  }

  providerModels(name: ProviderName, { signal, geminiKey }: CallOptions = {}) {
    return this.request<ProviderModels>(`/api/providers/${name}/models`, {
      signal,
      headers: name === "gemini" ? keyHeader(geminiKey) : {},
    });
  }

  chat(body: ChatRequest, { signal, geminiKey }: CallOptions = {}) {
    return this.request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", ...keyHeader(geminiKey) },
      signal,
    });
  }

  /**
   * Streams an answer. Resolves with the authoritative `done` payload; rejects with ApiError
   * on an HTTP error, an `error` event, or a connection that closes before `done`.
   */
  async chatStream(
    body: ChatRequest,
    onEvent: (event: StreamEvent) => void,
    { signal, geminiKey }: CallOptions = {},
  ): Promise<ChatResponse> {
    let response: Response;
    try {
      response = await this.fetchImpl(`${this.base}/api/chat/stream`, {
        method: "POST",
        body: JSON.stringify(body),
        headers: this.headers({
          "Content-Type": "application/json",
          Accept: "text/event-stream",
          ...keyHeader(geminiKey),
        }),
        signal,
      });
    } catch (exc) {
      if (exc instanceof DOMException && exc.name === "AbortError") throw exc;
      throw new ApiError(0, "network_error", NETWORK_MESSAGE);
    }
    if (!response.ok) throw await readError(response);
    if (!response.body) throw new ApiError(0, "stream_unsupported", "Streaming isn't supported here.");

    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    const parser = new SseParser();
    const result: { final: ChatResponse | null } = { final: null };

    const handle = (raw: { event: string; data: string }) => {
      let data: unknown;
      try {
        data = JSON.parse(raw.data);
      } catch {
        return; // ignore malformed frames rather than failing the whole answer
      }
      const event = { event: raw.event, data } as StreamEvent;
      if (event.event === "error") {
        throw new ApiError(200, event.data.code, event.data.message);
      }
      if (event.event === "done") result.final = event.data;
      if (["retrieved", "token", "done"].includes(event.event)) onEvent(event);
    };

    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        for (const raw of parser.push(value)) handle(raw);
      }
      for (const raw of parser.flush()) handle(raw);
    } catch (exc) {
      if (exc instanceof ApiError) throw exc;
      if (exc instanceof DOMException && exc.name === "AbortError") throw exc;
      throw new ApiError(0, "stream_interrupted", "The connection dropped before the answer finished.");
    } finally {
      reader.releaseLock();
    }
    if (!result.final) {
      throw new ApiError(0, "stream_interrupted", "The connection dropped before the answer finished.");
    }
    return result.final;
  }

  /**
   * Uploads with progress. fetch() can't report upload progress, so this uses XMLHttpRequest.
   * `onProgress` gets 0..1 while bytes are sent; `onIndexing` fires once the server has the
   * file and is extracting, chunking and embedding it.
   */
  uploadDocument(
    file: File,
    chunking: ChunkingConfig,
    handlers: { onProgress?: (fraction: number) => void; onIndexing?: () => void } = {},
    signal?: AbortSignal,
  ): Promise<DocumentInfo> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${this.base}/api/documents`);
      xhr.setRequestHeader("X-Session-ID", this.sessionId);
      xhr.responseType = "json";

      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) handlers.onProgress?.(e.loaded / e.total);
      };
      xhr.upload.onload = () => {
        handlers.onProgress?.(1);
        handlers.onIndexing?.();
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) resolve(xhr.response as DocumentInfo);
        else reject(errorFromBody(xhr.status, xhr.response));
      };
      xhr.onerror = () => reject(new ApiError(0, "network_error", NETWORK_MESSAGE));
      xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
      signal?.addEventListener("abort", () => xhr.abort(), { once: true });

      const form = new FormData();
      form.append("file", file);
      form.append("strategy", chunking.strategy);
      form.append("chunk_size", String(chunking.chunk_size));
      form.append("overlap", String(chunking.overlap));
      xhr.send(form);
    });
  }
}

export function isAbort(exc: unknown): boolean {
  return exc instanceof DOMException && exc.name === "AbortError";
}

export function messageOf(exc: unknown): string {
  if (exc instanceof ApiError) return exc.message;
  if (exc instanceof Error) return exc.message;
  return "Something went wrong.";
}
