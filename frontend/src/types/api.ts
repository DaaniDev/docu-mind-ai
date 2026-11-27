// Mirrors the FastAPI/Pydantic schemas in backend/app/schemas. Keep the two in sync.

export type ProviderName = "ollama" | "gemini";
export type ChunkStrategy = "fixed" | "overlap" | "sentence";
export type RetrievalMode = "semantic" | "hybrid";

export interface HealthResponse {
  status: "ok";
  app: string;
  version: string;
  environment: "local" | "cloud";
}

export interface ProviderStatus {
  name: ProviderName;
  configured: boolean;
  model: string;
}

export interface RetrievalDefaults {
  top_k: number;
  max_top_k: number;
  threshold: number;
  modes: RetrievalMode[];
  reranking: boolean;
}

export interface ChunkingDefaults {
  strategy: ChunkStrategy;
  chunk_size: number;
  overlap: number;
  strategies: ChunkStrategy[];
  min_chunk_size: number;
  max_chunk_size: number;
}

export interface ServerConfig {
  environment: "local" | "cloud";
  default_provider: ProviderName;
  providers: ProviderStatus[];
  model_selection: boolean;
  /** Users may send their own Gemini key (X-Gemini-Key header) */
  user_api_keys: boolean;
  max_upload_mb: number;
  max_files_per_session: number;
  allowed_extensions: string[];
  max_pdf_pages: number;
  max_passages_per_document: number;
  retrieval: RetrievalDefaults;
  chunking: ChunkingDefaults;
}

export interface ProviderModels {
  provider: ProviderName;
  default_model: string;
  models: string[];
}

export interface ChunkingConfig {
  strategy: ChunkStrategy;
  chunk_size: number;
  overlap: number;
}

export interface DocumentInfo {
  id: string;
  filename: string;
  file_type: "pdf" | "txt" | "md";
  size_bytes: number;
  page_count: number;
  char_count: number;
  created_at: string;
  chunk_count: number;
  chunking: ChunkingConfig | null;
  /** "indexing" while the server embeds it in the background, then "ready" or "failed" */
  status: "indexing" | "ready" | "failed";
  progress: number;
  error: string | null;
  /** While indexing: documents (any session) that will be processed first. */
  queue_position: number;
}

export interface DocumentList {
  documents: DocumentInfo[];
  max_files: number;
}

export interface IndexStats {
  embedding_model: string;
  dimension: number | null;
  vector_count: number;
  document_count: number;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatRequest {
  question: string;
  history: ChatTurn[];
  top_k?: number;
  threshold?: number;
  doc_ids?: string[];
  provider?: ProviderName;
  model?: string;
  debug?: boolean;
}

export interface RetrievedChunk {
  rank: number;
  score: number;
  chunk_id: string;
  doc_id: string;
  filename: string;
  page: number | null;
  text: string;
}

export interface Source {
  /** The [n] number used in the answer text */
  index: number;
  chunk_id: string;
  doc_id: string;
  filename: string;
  page: number | null;
  score: number;
  excerpt: string;
  cited: boolean;
}

export interface Latency {
  embed_ms: number;
  search_ms: number;
  condense_ms: number;
  generation_ms: number;
  total_ms: number;
}

export interface DebugInfo {
  retrieved: RetrievedChunk[];
  context_chunks_used: number;
  prompt_chars: number;
  threshold: number;
  top_k: number;
}

export interface ChatResponse {
  answer: string;
  grounded: boolean;
  sources: Source[];
  standalone_question: string | null;
  provider: string | null;
  model: string | null;
  latency: Latency;
  debug: DebugInfo | null;
}

/** Events sent by POST /api/chat/stream */
export type StreamEvent =
  | { event: "retrieved"; data: { sources: Source[]; standalone_question: string | null } }
  | { event: "token"; data: { text: string } }
  | { event: "done"; data: ChatResponse }
  | { event: "error"; data: { code: string; message: string } };
