import { cx } from "./lib/cx";
import { FilePlus2, RotateCw } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Brand } from "./components/Brand";
import { ChatView } from "./components/chat/ChatView";
import { InspectorPanel } from "./components/panel/InspectorPanel";
import { SettingsPanel } from "./components/panel/SettingsPanel";
import { type PanelTab, SidePanel } from "./components/panel/SidePanel";
import { Sidebar } from "./components/sidebar/Sidebar";
import { Button, Spinner } from "./components/ui";
import { type AssistantMessage, useChat } from "./hooks/useChat";
import { useDocuments } from "./hooks/useDocuments";
import { useGeminiKey } from "./hooks/useGeminiKey";
import { useProviderModels } from "./hooks/useProviderModels";
import { useServer } from "./hooks/useServer";
import { useSettings } from "./hooks/useSettings";
import { ApiClient } from "./lib/api";
import { PROVIDER_LABEL } from "./lib/providers";
import { loadSessionId, newSessionId, saveSessionId } from "./lib/session";
import type { ServerConfig } from "./types/api";

export default function App() {
  const [sessionId, setSessionId] = useState(loadSessionId);
  const [client] = useState(() => new ApiClient({ sessionId }));
  const { state, retry } = useServer(client);

  if (state.status !== "ready") {
    return <ConnectionScreen state={state} onRetry={retry} />;
  }
  return (
    <Workspace
      key={sessionId}
      client={client}
      config={state.config}
      sessionId={sessionId}
      onNewSession={() => {
        const id = newSessionId();
        client.switchSession(id);
        saveSessionId(id);
        setSessionId(id);
      }}
    />
  );
}

function ConnectionScreen({
  state,
  onRetry,
}: {
  state: ReturnType<typeof useServer>["state"];
  onRetry: () => void;
}) {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-lamp-900 px-6 text-lamp-100">
      <div className="w-full max-w-md">
        <Brand />
        {state.status === "error" ? (
          <div className="mt-8" role="alert">
            <h1 className="font-serif text-xl font-semibold text-sheet">Can't connect to the server</h1>
            <p className="mt-2 text-sm text-lamp-200">{state.message}</p>
            <p className="mt-2 text-sm text-lamp-300">
              Running locally? Start the API with <code className="text-mark">uvicorn app.main:app</code>{" "}
              from the backend folder.
            </p>
            <Button tone="primary" onClick={onRetry} className="mt-5 bg-mark! text-lamp-950! hover:bg-mark-soft!">
              <RotateCw className="size-4" aria-hidden /> Try again
            </Button>
          </div>
        ) : (
          <div className="mt-8" role="status">
            <p className="flex items-center gap-2 text-sm text-lamp-200">
              <Spinner className="size-4 text-mark" />
              {state.status === "waking" ? "Starting the server" : "Connecting"}
            </p>
            {state.status === "waking" && <WakingHelp since={state.since} wakeUrl={state.wakeUrl} />}
          </div>
        )}
      </div>
    </main>
  );
}

/** After 20 s, offer a real browser visit: some free hosts only wake for those. */
function WakingHelp({ since, wakeUrl }: { since: number; wakeUrl: string | null }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = window.setTimeout(() => setSlow(true), Math.max(0, since + 20_000 - Date.now()));
    return () => window.clearTimeout(t);
  }, [since]);
  return (
    <>
      <p className="mt-2 text-sm text-lamp-300">
        The demo runs on free hosting that sleeps when nobody is using it. The first visit can
        take up to a minute while it wakes up.
      </p>
      {slow && wakeUrl && (
        <p className="mt-3 text-sm text-lamp-200">
          Still starting?{" "}
          <a
            href={wakeUrl}
            target="_blank"
            rel="noreferrer noopener"
            className="font-medium text-mark underline-offset-2 hover:underline"
          >
            Open the server in a new tab
          </a>{" "}
          to wake it, then come back here. This page keeps trying.
        </p>
      )}
    </>
  );
}

function Workspace({
  client,
  config,
  sessionId,
  onNewSession,
}: {
  client: ApiClient;
  config: ServerConfig;
  sessionId: string;
  onNewSession: () => void;
}) {
  const gemini = useGeminiKey();
  const { settings: s, overrides, update, reset, setDeveloperMode } = useSettings(
    config,
    Boolean(gemini.key),
  );
  const settings = s!; // config is loaded, so settings are always resolved here
  const isGemini = settings.provider === "gemini";
  const ownKey = isGemini && Boolean(gemini.key);
  const serverHasGeminiKey = config.providers.some((p) => p.name === "gemini" && p.configured);
  // Without any Gemini key, questions can't be answered: say so before the user types.
  const keyMissing = isGemini && !gemini.key && !serverHasGeminiKey;
  const docs = useDocuments(client, config, sessionId);
  const chat = useChat(client, sessionId);

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  const [tab, setTab] = useState<PanelTab>("settings");
  const [inspectedId, setInspectedId] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const isWide = useMediaQuery("(min-width: 80rem)");

  const models = useProviderModels(
    client,
    settings.provider,
    (config.model_selection || ownKey) && !keyMissing && tab === "settings" && (isWide || panelOpen),
    isGemini ? gemini.key : null,
  );

  const assistants = useMemo(
    () => chat.messages.filter((m): m is AssistantMessage => m.role === "assistant"),
    [chat.messages],
  );
  const inspected = assistants.find((m) => m.id === inspectedId) ?? assistants.at(-1) ?? null;
  const inspectedQuestion = useMemo(() => {
    if (!inspected) return null;
    const i = chat.messages.findIndex((m) => m.id === inspected.id);
    const q = chat.messages[i - 1];
    return q?.role === "user" ? q.content : null;
  }, [chat.messages, inspected]);

  const scopeCount = docs.scope ? docs.scope.length : docs.ready.length;
  const indexingDocs = useMemo(
    () => docs.documents.filter((d) => d.status === "indexing"),
    [docs.documents],
  );
  const configuredModel = config.providers.find((p) => p.name === settings.provider)?.model;
  const modelLabel = `${settings.model ?? configuredModel} (${PROVIDER_LABEL[settings.provider]})`;

  const send = useCallback(
    (text: string) => {
      setInspectedId(null); // follow the newest answer
      void chat.send(text, {
        provider: settings.provider,
        model: settings.model,
        topK: settings.topK,
        threshold: settings.threshold,
        docIds: docs.scope,
        debug: settings.developerMode,
        geminiKey: isGemini ? gemini.key : null,
      });
    },
    [chat, settings, docs.scope, isGemini, gemini.key],
  );

  const openPanel = useCallback((t: PanelTab) => {
    setTab(t);
    setPanelOpen(true);
  }, []);

  const inspect = useCallback(
    (id: string) => {
      setInspectedId(id);
      openPanel("inspector");
    },
    [openPanel],
  );

  const toggleDeveloper = useCallback(
    (on: boolean) => {
      setDeveloperMode(on);
      if (on) openPanel("inspector");
    },
    [openPanel, setDeveloperMode],
  );

  const addFiles = useCallback(() => fileInput.current?.click(), []);

  // Drop files anywhere on the page.
  useEffect(() => {
    let depth = 0;
    const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes("Files");
    const enter = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth += 1;
      setDragging(true);
    };
    const leave = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setDragging(false);
    };
    const over = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
    };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0;
      setDragging(false);
      const files = Array.from(e.dataTransfer?.files ?? []);
      if (files.length) docs.upload(files, settings.chunking);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, [docs, settings.chunking]);

  // Escape closes whichever drawer is open.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setSidebarOpen(false);
      setPanelOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const panel = (
    <SidePanel
      tab={tab}
      onTab={setTab}
      onClose={isWide ? undefined : () => setPanelOpen(false)}
      settings={
        <SettingsPanel
          config={config}
          settings={settings}
          overrides={overrides}
          models={models.state}
          gemini={gemini}
          onRetryModels={models.retry}
          onChange={update}
          onReset={reset}
          onDeveloperMode={toggleDeveloper}
        />
      }
      inspector={
        <InspectorPanel
          message={inspected}
          question={inspectedQuestion}
          developerMode={settings.developerMode}
          onDeveloperMode={toggleDeveloper}
        />
      }
    />
  );

  return (
    <div className="flex h-dvh overflow-hidden">
      <input
        ref={fileInput}
        type="file"
        multiple
        accept={config.allowed_extensions.join(",")}
        className="sr-only"
        tabIndex={-1}
        aria-hidden
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          if (files.length) docs.upload(files, settings.chunking);
          e.target.value = "";
          setSidebarOpen(true);
        }}
      />

      {/* Documents: docked from lg, a drawer below */}
      <div className="hidden w-72 shrink-0 lg:block">
        <Sidebar config={config} docs={docs} onAddFiles={addFiles} onNewSession={onNewSession} />
      </div>
      <Drawer side="left" open={sidebarOpen} onClose={() => setSidebarOpen(false)} label="Documents">
        <Sidebar
          config={config}
          docs={docs}
          onAddFiles={addFiles}
          onNewSession={onNewSession}
          onClose={() => setSidebarOpen(false)}
        />
      </Drawer>

      <main className="min-w-0 flex-1">
        <ChatView
          messages={chat.messages}
          busy={chat.isBusy}
          documents={docs.ready}
          indexing={indexingDocs}
          scopeCount={scopeCount}
          documentsLoading={docs.load.status === "loading"}
          modelLabel={modelLabel}
          developerMode={settings.developerMode}
          inspectedId={inspected?.id ?? null}
          maxUploadMb={config.max_upload_mb}
          allowedTypes={config.allowed_extensions.map((e) => e.slice(1).toUpperCase()).join(", ")}
          onSend={send}
          onStop={chat.stop}
          onClear={chat.clear}
          onInspect={inspect}
          onOpenSidebar={() => setSidebarOpen(true)}
          onOpenPanel={() => openPanel(tab)}
          onAddFiles={addFiles}
          onToggleDeveloper={() => toggleDeveloper(!settings.developerMode)}
          blockedReason={
            keyMissing
              ? config.user_api_keys
                ? "Add your Gemini API key in Settings to ask questions"
                : "Gemini isn't set up on this server"
              : null
          }
          onFixBlocked={config.user_api_keys ? () => openPanel("settings") : undefined}
        />
      </main>

      {/* Settings and inspector: docked from xl, a drawer below */}
      {isWide ? (
        <div className="w-[23rem] shrink-0">{panel}</div>
      ) : (
        <Drawer side="right" open={panelOpen} onClose={() => setPanelOpen(false)} label="Settings and inspector">
          {panel}
        </Drawer>
      )}

      {dragging && (
        <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-lamp-900/75 p-6">
          <div className="flex flex-col items-center rounded-lg border-2 border-dashed border-mark px-10 py-8 text-center text-sheet">
            <FilePlus2 className="size-8 text-mark" aria-hidden />
            <p className="mt-3 font-serif text-xl font-semibold">Drop to add to your documents</p>
            <p className="mt-1 text-sm text-lamp-200">
              {config.allowed_extensions.map((e) => e.slice(1).toUpperCase()).join(", ")}, up to{" "}
              {config.max_upload_mb} MB each
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

function Drawer({
  side,
  open,
  onClose,
  label,
  children,
}: {
  side: "left" | "right";
  open: boolean;
  onClose: () => void;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cx("fixed inset-0 z-40", side === "left" && "lg:hidden", !open && "pointer-events-none")}
      aria-hidden={!open}
      inert={!open}
    >
      <div
        className={cx("absolute inset-0 bg-lamp-950/40 transition-opacity", open ? "opacity-100" : "opacity-0")}
        onClick={onClose}
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={label}
        className={cx(
          "absolute top-0 bottom-0 w-[min(23rem,88vw)] shadow-xl transition-transform duration-200",
          side === "left" ? "left-0" : "right-0",
          open ? "translate-x-0" : side === "left" ? "-translate-x-full" : "translate-x-full",
        )}
      >
        {children}
      </div>
    </div>
  );
}

function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mql = window.matchMedia(query);
    const onChange = () => setMatches(mql.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, [query]);
  return matches;
}
