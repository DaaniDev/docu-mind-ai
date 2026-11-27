import { RotateCcw } from "lucide-react";
import type { ReactNode } from "react";
import type { GeminiKeyApi } from "../../hooks/useGeminiKey";
import type { ModelsState } from "../../hooks/useProviderModels";
import { type EffectiveSettings, type SettingsOverrides, isUsable } from "../../hooks/useSettings";
import { cx } from "../../lib/cx";
import { ENABLED_PROVIDERS, PROVIDER_LABEL } from "../../lib/providers";
import type { ChunkStrategy, ProviderName, ServerConfig } from "../../types/api";
import { Button, NumberField, RangeField, Segmented, Spinner, Switch } from "../ui";
import { GeminiKeyField } from "./GeminiKeyField";

const PROVIDER_NOTE: Record<ProviderName, string> = {
  ollama: "Runs on your machine",
  gemini: "Google's API",
};
const STRATEGY_HINT: Record<ChunkStrategy, string> = {
  sentence: "Packs whole sentences into each passage, so none are cut in half.",
  overlap: "Fixed-length windows that overlap, so text near a boundary appears twice.",
  fixed: "Back-to-back windows of a fixed length. Fastest, but can split sentences.",
};

interface Props {
  config: ServerConfig;
  settings: EffectiveSettings;
  overrides: SettingsOverrides;
  models: ModelsState;
  gemini: GeminiKeyApi;
  onRetryModels: () => void;
  onChange: (patch: SettingsOverrides) => void;
  onReset: () => void;
  onDeveloperMode: (on: boolean) => void;
}

function Group({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="border-b border-rule px-5 py-5 last:border-b-0">
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      {note && <p className="mt-0.5 text-xs text-ink-faint">{note}</p>}
      <div className="mt-4 space-y-5">{children}</div>
    </section>
  );
}

export function SettingsPanel({
  config,
  settings,
  overrides,
  models,
  gemini,
  onRetryModels,
  onChange,
  onReset,
  onDeveloperMode,
}: Props) {
  const providerStatus = config.providers.find((p) => p.name === settings.provider);
  const configuredModel = providerStatus?.model ?? "";
  const hybridAvailable = config.retrieval.modes.includes("hybrid");
  const { chunking } = settings;
  const customised = Object.keys(overrides).length > 0;
  const isGemini = settings.provider === "gemini";
  const ownKey = isGemini && Boolean(gemini.key);
  // No key anywhere yet: the key field explains what to do, so don't list models.
  const keyMissing = isGemini && !gemini.key && !providerStatus?.configured;
  const canChooseModel = (config.model_selection || ownKey) && !keyMissing;
  const shown = config.providers.filter((p) => ENABLED_PROVIDERS.includes(p.name));

  return (
    <div>
      <Group
        title="Answer model"
        note={shown.length === 1 ? `Answers are written by ${PROVIDER_LABEL[shown[0]!.name]}.` : undefined}
      >
        {shown.length > 1 && (
          <div role="radiogroup" aria-label="Provider" className="grid grid-cols-2 gap-2">
            {shown.map((p) => {
              const selected = settings.provider === p.name;
              const unavailable = !isUsable(config, p.name);
              return (
                <button
                  key={p.name}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  disabled={unavailable}
                  onClick={() => onChange({ provider: p.name })}
                  title={
                    unavailable
                      ? p.name === "ollama"
                        ? "Ollama is turned off in cloud mode"
                        : "No Gemini API key is set on the server"
                      : undefined
                  }
                  className={cx(
                    "rounded-md border px-3 py-2 text-left transition-colors",
                    "disabled:cursor-not-allowed disabled:opacity-55",
                    selected
                      ? "border-lamp-700 bg-lamp-100/70 shadow-[inset_0_0_0_1px_var(--color-lamp-700)]"
                      : "border-rule enabled:hover:border-rule-strong",
                  )}
                >
                  <span className="block text-sm font-medium text-ink">{PROVIDER_LABEL[p.name]}</span>
                  <span className="block text-xs text-ink-faint">
                    {unavailable ? "Not available here" : PROVIDER_NOTE[p.name]}
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {isGemini && config.user_api_keys && (
          <GeminiKeyField
            gemini={gemini}
            serverHasKey={Boolean(providerStatus?.configured)}
            check={ownKey ? models : { status: "idle" }}
            onRetryCheck={onRetryModels}
          />
        )}

        <div>
          <label htmlFor="model" className="text-sm font-medium text-ink">
            Model
          </label>
          {!canChooseModel ? (
            <p className="mt-1 text-sm text-ink-soft">
              {configuredModel}
              <span className="block text-xs text-ink-faint">
                {keyMissing
                  ? "Add your key above to choose another model."
                  : config.user_api_keys && isGemini
                    ? "Fixed by the server. Add your own key to choose another model."
                    : "Fixed by the server for this demo."}
              </span>
            </p>
          ) : models.status === "ready" ? (
            <select
              id="model"
              value={settings.model ?? ""}
              // Record the provider too, so the choice sticks even if it was never picked explicitly.
              onChange={(e) => onChange({ provider: settings.provider, model: e.target.value || undefined })}
              className="mt-1.5 w-full rounded-md border border-rule bg-sheet px-2.5 py-1.5 text-sm text-ink focus:border-lamp-500 focus:outline-none"
            >
              <option value="">Default ({models.defaultModel})</option>
              {models.models
                .filter((m) => m !== models.defaultModel)
                .map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
            </select>
          ) : ownKey ? (
            // The key field above already shows progress or the error for this request.
            <p className="mt-1 text-sm text-ink-soft">{settings.model ?? configuredModel}</p>
          ) : models.status === "error" ? (
            <div className="mt-1.5 rounded-md bg-alert-soft px-3 py-2 text-sm text-alert">
              <p>{models.message}</p>
              <button
                type="button"
                onClick={onRetryModels}
                className="mt-1 font-medium underline-offset-2 hover:underline"
              >
                Check again
              </button>
            </div>
          ) : (
            <p className="mt-1.5 flex items-center gap-2 text-sm text-ink-faint">
              <Spinner /> Checking available models
            </p>
          )}
        </div>
      </Group>

      <Group title="Retrieval" note="How passages are found for each question.">
        <RangeField
          label="Passages to retrieve"
          value={settings.topK}
          min={1}
          max={config.retrieval.max_top_k}
          step={1}
          onChange={(topK) => onChange({ topK })}
          hint="More passages give the model more context but make answers slower."
        />
        <RangeField
          label="Similarity threshold"
          value={settings.threshold}
          min={0}
          max={1}
          step={0.05}
          format={(v) => v.toFixed(2)}
          onChange={(threshold) => onChange({ threshold })}
          hint="Passages scoring below this are ignored. If none pass, you get a not-found answer instead of a guess."
        />
        <div>
          <p className="mb-2 text-sm font-medium text-ink">Search method</p>
          <Segmented
            label="Search method"
            value={settings.mode}
            onChange={(mode) => onChange({ mode })}
            options={[
              { value: "semantic", label: "Semantic" },
              {
                value: "hybrid",
                label: "Hybrid",
                disabled: !hybridAvailable,
                title: hybridAvailable ? undefined : "Hybrid search isn't enabled on this server yet",
              },
            ]}
          />
          <p className="mt-1.5 text-xs text-ink-faint">
            {settings.mode === "hybrid"
              ? "Combines meaning-based search with keyword matching."
              : hybridAvailable
                ? "Finds passages by meaning."
                : "Finds passages by meaning. Hybrid keyword search isn't enabled on this server yet."}
          </p>
        </div>
        <Switch
          label="Rerank results"
          checked={settings.rerank}
          disabled={!config.retrieval.reranking}
          onChange={(rerank) => onChange({ rerank })}
          description={
            config.retrieval.reranking
              ? "Re-scores the passages with a cross-encoder for better ordering."
              : "Cross-encoder reranking isn't enabled on this server yet."
          }
        />
      </Group>

      <Group title="New uploads" note="Applies to files you add from now on.">
        <div>
          <p className="mb-2 text-sm font-medium text-ink">Splitting</p>
          <Segmented<ChunkStrategy>
            label="Chunking strategy"
            value={chunking.strategy}
            onChange={(strategy) =>
              onChange({
                chunking: { ...chunking, strategy, overlap: strategy === "fixed" ? 0 : chunking.overlap },
              })
            }
            options={config.chunking.strategies.map((s) => ({
              value: s,
              label: s === "sentence" ? "Sentences" : s === "overlap" ? "Overlapping" : "Fixed",
            }))}
          />
          <p className="mt-1.5 text-xs text-ink-faint">{STRATEGY_HINT[chunking.strategy]}</p>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <NumberField
            label="Passage length"
            suffix="chars"
            value={chunking.chunk_size}
            min={config.chunking.min_chunk_size}
            max={config.chunking.max_chunk_size}
            step={50}
            onChange={(chunk_size) =>
              onChange({
                chunking: {
                  ...chunking,
                  chunk_size: clamp(chunk_size, config.chunking.min_chunk_size, config.chunking.max_chunk_size),
                  overlap: Math.min(chunking.overlap, Math.max(0, chunk_size - 1)),
                },
              })
            }
          />
          <NumberField
            label="Overlap"
            suffix="chars"
            value={chunking.overlap}
            min={0}
            max={chunking.chunk_size - 1}
            step={10}
            disabled={chunking.strategy === "fixed"}
            onChange={(overlap) =>
              onChange({ chunking: { ...chunking, overlap: clamp(overlap, 0, chunking.chunk_size - 1) } })
            }
          />
        </div>
      </Group>

      <Group title="Developer mode">
        <Switch
          label="Record retrieval details"
          checked={settings.developerMode}
          onChange={onDeveloperMode}
          description="Shows retrieved passages, similarity scores and timings for each new answer in the Inspector."
        />
      </Group>

      <div className="px-5 pb-6">
        <Button onClick={onReset} disabled={!customised} className="-ml-3">
          <RotateCcw className="size-3.5" aria-hidden /> Reset to server defaults
        </Button>
      </div>
    </div>
  );
}

function clamp(n: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, Math.round(n)));
}
