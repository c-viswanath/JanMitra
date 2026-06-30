"use client";

import { AgentTimeline, type TimelineEvent } from "@/components/try/agent-timeline";
import { ConversationCounters, type CounterState } from "@/components/try/conversation-counters";
import { TextInput } from "@/components/try/text-input";
import { type ConversationTurn, TranscriptPane } from "@/components/try/transcript-pane";
import { VoiceRecorder } from "@/components/try/voice-recorder";
import { cn } from "@/lib/utils/cn";
import { Keyboard, Mic } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

// ─── Types ────────────────────────────────────────────────────────────────────

type InputMode = "voice" | "text";

type Language = {
  code: string;
  label: string;
};

type StateConfig = {
  name: string;
  defaultLanguage: string;
  languages: Language[];
};

const STATE_CONFIGS: Record<string, StateConfig> = {
  Odisha: {
    name: "Odisha",
    defaultLanguage: "or",
    languages: [
      { code: "or", label: "Odia" },
      { code: "hi", label: "Hindi" },
      { code: "en", label: "English" },
      { code: "bn", label: "Bengali" },
      { code: "te", label: "Telugu" },
      { code: "sat", label: "Santali" },
      { code: "kxu", label: "Kui" },
      { code: "hoc", label: "Ho" },
    ],
  },
  Telangana: {
    name: "Telangana",
    defaultLanguage: "te",
    languages: [
      { code: "te", label: "Telugu" },
      { code: "ur", label: "Urdu" },
      { code: "hi", label: "Hindi" },
      { code: "en", label: "English" },
    ],
  },
};

// Flat language list kept for backward-compat with existing code paths
const LANGUAGES: Language[] = STATE_CONFIGS.Odisha.languages;

// SSE event shape coming from orchestrator /conversations/{id}/stream
interface OrchestratorStreamEvent {
  event:
    | "turn.started"
    | "transcribed"
    | "plan"
    | "tool.start"
    | "tool.end"
    | "response.text"
    | "response.audio"
    | "turn.ended"
    | "error";
  data: Record<string, unknown>;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function nowHHMMSS(): string {
  const d = new Date();
  return [d.getHours(), d.getMinutes(), d.getSeconds()]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}

function uid(): string {
  return Math.random().toString(36).slice(2, 10);
}

// ─── Page component ───────────────────────────────────────────────────────────

// Demo identity: the /try sandbox speaks as a real seeded citizen so the agent
// can call tools (file_grievance, check_disbursement_status) without asking the
// caller for a UUID. Override via NEXT_PUBLIC_DEMO_CITIZEN_ID.
const DEMO_CITIZEN_ID =
  process.env.NEXT_PUBLIC_DEMO_CITIZEN_ID ?? "00266fe5-5584-39d6-553b-b81bddfe6de6";

export default function TryPage() {
  const [inputMode, setInputMode] = useState<InputMode>("voice");
  const [pilotState, setPilotState] = useState<string>("Odisha");
  const [language, setLanguage] = useState<Language>(LANGUAGES[0]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [turns, setTurns] = useState<ConversationTurn[]>([]);
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [counters, setCounters] = useState<CounterState>({
    turns: 0,
    costInr: 0,
    latencyMs: null,
  });
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [isBusy, setIsBusy] = useState(false);

  // Timing references
  const t0Ref = useRef<number>(0);
  const t2Ref = useRef<number | null>(null); // SSE 'respond' event arrived
  const sseAbortRef = useRef<AbortController | null>(null);

  // ── Conversation lifecycle ─────────────────────────────────────────────────

  const ensureConversation = useCallback(async (): Promise<string> => {
    if (conversationId) return conversationId;

    const res = await fetch("/api/proxy/orchestrator/conversations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        channel: "web",
        language: language.code,
        citizen_id: DEMO_CITIZEN_ID,
        metadata: { pilot_state: pilotState },
      }),
    });
    if (!res.ok) {
      throw new Error(`Failed to create conversation: ${res.status}`);
    }
    const data = (await res.json()) as { conversation_id: string };
    setConversationId(data.conversation_id);
    return data.conversation_id;
  }, [conversationId, language.code, pilotState]);

  // ── SSE streaming ─────────────────────────────────────────────────────────

  const subscribeToStream = useCallback(
    (convId: string) => {
      sseAbortRef.current?.abort();
      const controller = new AbortController();
      sseAbortRef.current = controller;

      const url = `/api/proxy/orchestrator/conversations/${convId}/stream`;
      const source = new EventSource(url);

      source.onmessage = (e: MessageEvent) => {
        let parsed: OrchestratorStreamEvent;
        try {
          parsed = JSON.parse(String(e.data)) as OrchestratorStreamEvent;
        } catch {
          return;
        }

        const ts = nowHHMMSS();

        switch (parsed.event) {
          case "transcribed": {
            const text = String(parsed.data.text ?? "");
            addTimelineEvent({
              kind: "transcribe",
              label: "transcribe",
              detail: text.slice(0, 120),
              timestamp: ts,
            });
            // Replace loading skeleton for user turn
            setTurns((prev) =>
              prev.map((t) =>
                t.isLoading && t.role === "user"
                  ? { ...t, isLoading: false, loadingState: undefined, text }
                  : t
              )
            );
            // Add thinking skeleton for assistant
            addTurn({
              role: "assistant",
              text: "",
              isLoading: true,
              loadingState: "thinking",
            });
            break;
          }

          case "plan": {
            const intent = String(parsed.data.intent ?? "");
            addTimelineEvent({
              kind: "plan",
              label: "plan",
              detail: intent ? `intent: ${intent}` : "classifying intent",
              timestamp: ts,
            });
            break;
          }

          case "tool.start": {
            const toolName = String(parsed.data.tool ?? "");
            addTimelineEvent({
              kind: "tool",
              label: toolName,
              detail: "calling…",
              timestamp: ts,
            });
            break;
          }

          case "tool.end": {
            const toolName = String(parsed.data.tool ?? "");
            const latency =
              typeof parsed.data.latency_ms === "number" ? parsed.data.latency_ms : undefined;
            // Update the last tool event with latency
            setEvents((prev) => {
              const idx = [...prev]
                .reverse()
                .findIndex((ev) => ev.kind === "tool" && ev.label === toolName);
              if (idx < 0) return prev;
              const realIdx = prev.length - 1 - idx;
              const updated = [...prev];
              updated[realIdx] = {
                ...updated[realIdx],
                detail: String(parsed.data.status ?? "ok"),
                latencyMs: latency,
              };
              return updated;
            });
            break;
          }

          case "response.text": {
            const text = String(parsed.data.text ?? "");
            t2Ref.current = performance.now();
            // Replace thinking skeleton
            setTurns((prev) =>
              prev.map((t) =>
                t.isLoading && t.role === "assistant"
                  ? { ...t, isLoading: false, loadingState: undefined, text }
                  : t
              )
            );
            addTimelineEvent({
              kind: "respond",
              label: "respond",
              detail: `turns: ${counters.turns + 1}`,
              timestamp: ts,
            });
            break;
          }

          case "response.audio": {
            const audioUrl = String(parsed.data.url ?? "");
            if (audioUrl) {
              setTurns((prev) => {
                const idx = [...prev]
                  .reverse()
                  .findIndex((t) => t.role === "assistant" && !t.isLoading);
                if (idx < 0) return prev;
                const realIdx = prev.length - 1 - idx;
                const updated = [...prev];
                updated[realIdx] = { ...updated[realIdx], audioUrl };
                return updated;
              });
            }
            // t3 = audio ready
            const t3 = performance.now();
            const latencyMs = t3 - t0Ref.current;
            setCounters((c) => ({
              ...c,
              latencyMs,
              turns: c.turns + 1,
            }));
            setIsBusy(false);
            break;
          }

          case "turn.ended": {
            const cost = typeof parsed.data.cost_inr === "number" ? parsed.data.cost_inr : 0;
            setCounters((c) => ({
              ...c,
              costInr: c.costInr + cost,
              turns: c.turns + 1,
            }));
            setIsBusy(false);
            break;
          }

          case "error": {
            setErrorMessage("I didn't catch that — try again");
            setIsBusy(false);
            // Clear loading skeletons
            setTurns((prev) => prev.filter((t) => !t.isLoading));
            break;
          }
        }
      };

      source.onerror = () => {
        source.close();
      };

      controller.signal.addEventListener("abort", () => {
        source.close();
      });
    },
    [counters.turns]
  );

  // ── Helpers — stable refs via useCallback ────────────────────────────────

  const addTurn = useCallback((partial: Omit<ConversationTurn, "id" | "timestamp">) => {
    const turn: ConversationTurn = {
      id: uid(),
      timestamp: nowHHMMSS(),
      ...partial,
    };
    setTurns((prev) => [...prev, turn]);
  }, []);

  const addTimelineEvent = useCallback((partial: Omit<TimelineEvent, "id">) => {
    const event: TimelineEvent = { id: uid(), ...partial };
    setEvents((prev) => [...prev, event]);
  }, []);

  // ── Voice path ────────────────────────────────────────────────────────────

  function handleRecordStart() {
    setErrorMessage(null);
    addTimelineEvent({
      kind: "user.audio",
      label: "user.audio",
      detail: "recording audio",
      timestamp: nowHHMMSS(),
    });
  }

  const handleRecordStop = useCallback(
    async (blob: Blob, t0: number) => {
      t0Ref.current = t0;
      setIsBusy(true);
      setErrorMessage(null);

      // Add loading skeleton for user turn
      addTurn({ role: "user", text: "", isLoading: true, loadingState: "transcribing" });

      let convId: string;
      try {
        convId = await ensureConversation();
      } catch {
        setErrorMessage("Failed to start conversation — try again");
        setIsBusy(false);
        setTurns((prev) => prev.filter((t) => !t.isLoading));
        return;
      }

      subscribeToStream(convId);

      // Upload audio to voice-gateway
      const form = new FormData();
      form.append("audio", blob, "recording.webm");
      form.append("conversation_id", convId);
      form.append("source_language", language.code);

      try {
        const res = await fetch("/api/proxy/voice/voice/audio", {
          method: "POST",
          body: form,
        });
        if (!res.ok) {
          // Surface the upstream stage that failed so the user isn't
          // staring at "Transcribing..." forever.
          let detail = `voice-gateway returned ${res.status}`;
          try {
            const errBody = (await res.json()) as {
              detail?: { stage?: string; message?: string };
            };
            const stage = errBody?.detail?.stage;
            const msg = errBody?.detail?.message;
            if (stage || msg) {
              detail = `${stage ?? "voice"} — ${msg ?? "failed"}`;
            }
          } catch {
            // body wasn't JSON; keep the generic detail
          }
          throw new Error(detail);
        }

        const data = (await res.json()) as {
          conversation_id: string;
          turn_no: number;
          user_text: string;
          assistant_text: string;
          language_detected: string;
          reply_language: string;
          audio_base64: string;
          audio_mime: string;
        };

        // 1. Resolve the user turn (replace transcribing skeleton with transcript)
        setTurns((prev) =>
          prev.map((t) =>
            t.role === "user" && t.isLoading
              ? { ...t, isLoading: false, loadingState: undefined, text: data.user_text }
              : t
          )
        );
        addTimelineEvent({
          kind: "transcribe",
          label: "transcribe",
          detail: data.user_text.slice(0, 80),
          timestamp: nowHHMMSS(),
        });

        // 2. Append assistant turn with text + audio
        addTurn({
          role: "assistant",
          text: data.assistant_text,
          isLoading: false,
        });
        addTimelineEvent({
          kind: "respond",
          label: "respond",
          detail: data.assistant_text.slice(0, 80),
          timestamp: nowHHMMSS(),
        });

        // 3. Play the synthesized audio
        try {
          const audioBytes = Uint8Array.from(atob(data.audio_base64), (c) => c.charCodeAt(0));
          const audioBlob = new Blob([audioBytes], { type: data.audio_mime });
          const audioUrl = URL.createObjectURL(audioBlob);
          const audioEl = new Audio(audioUrl);
          audioEl.onended = () => URL.revokeObjectURL(audioUrl);
          await audioEl.play();
        } catch (audioErr) {
          // Browser autoplay policy may block; transcript still updated.
          console.warn("audio playback blocked:", audioErr);
        }

        setIsBusy(false);
      } catch (err) {
        const detail = err instanceof Error ? err.message : "I didn't catch that — try again";
        setErrorMessage(detail);
        setIsBusy(false);
        setTurns((prev) => prev.filter((t) => !t.isLoading));
      }
    },
    [addTimelineEvent, addTurn, ensureConversation, language.code, subscribeToStream]
  );

  // ── Text path ─────────────────────────────────────────────────────────────

  const handleTextSend = useCallback(
    async (text: string) => {
      t0Ref.current = performance.now();
      setIsBusy(true);
      setErrorMessage(null);

      addTurn({ role: "user", text });
      addTimelineEvent({
        kind: "transcribe",
        label: "transcribe",
        detail: text.slice(0, 80),
        timestamp: nowHHMMSS(),
      });

      let convId: string;
      try {
        convId = await ensureConversation();
      } catch {
        setErrorMessage("Failed to start conversation — try again");
        setIsBusy(false);
        return;
      }

      subscribeToStream(convId);

      // Add thinking skeleton
      addTurn({
        role: "assistant",
        text: "",
        isLoading: true,
        loadingState: "thinking",
      });

      try {
        const res = await fetch("/api/proxy/voice/voice/text", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            conversation_id: convId,
            user_text: text,
            language: language.code,
          }),
        });
        if (!res.ok) throw new Error(`voice/text returned ${res.status}`);

        const data = (await res.json()) as {
          assistant_text?: string;
          response_text?: string;
          audio_url?: string;
          cost_inr?: number;
        };
        t2Ref.current = performance.now();

        // voice-gateway /voice/text returns `assistant_text`; keep response_text
        // as a fallback for the audio path's shape.
        const responseText = data.assistant_text ?? data.response_text ?? "";
        setTurns((prev) =>
          prev.map((t) =>
            t.isLoading && t.role === "assistant"
              ? {
                  ...t,
                  isLoading: false,
                  loadingState: undefined,
                  text: responseText,
                  audioUrl: data.audio_url,
                }
              : t
          )
        );

        const latencyMs = performance.now() - t0Ref.current;
        setCounters((c) => ({
          turns: c.turns + 1,
          costInr: c.costInr + (data.cost_inr ?? 0),
          latencyMs,
        }));
        addTimelineEvent({
          kind: "respond",
          label: "respond",
          detail: `turns: ${counters.turns + 1}`,
          timestamp: nowHHMMSS(),
        });
      } catch {
        setErrorMessage("I didn't catch that — try again");
        setTurns((prev) => prev.filter((t) => !t.isLoading));
      } finally {
        setIsBusy(false);
      }
    },
    [
      addTurn,
      addTimelineEvent,
      ensureConversation,
      language.code,
      subscribeToStream,
      counters.turns,
    ]
  );

  // Cleanup SSE on unmount
  useEffect(() => {
    return () => sseAbortRef.current?.abort();
  }, []);

  // Switch to text mode if permission denied
  useEffect(() => {
    if (permissionDenied) setInputMode("text");
  }, [permissionDenied]);

  // When pilot state changes, reset language to that state's default and
  // start a fresh conversation (the old conversation's citizen context
  // is tied to the previous state's scheme catalogue).
  useEffect(() => {
    const cfg = STATE_CONFIGS[pilotState];
    if (!cfg) return;
    const defaultLang = cfg.languages.find((l) => l.code === cfg.defaultLanguage)
      ?? cfg.languages[0];
    setLanguage(defaultLang);
    setConversationId(null);
    setTurns([]);
    setEvents([]);
    sseAbortRef.current?.abort();
  }, [pilotState]);

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <div className="flex flex-col h-full bg-bg-base">
      {/* ── Toolbar ── */}
      <header className="flex items-center justify-between px-6 py-3 border-b border-border bg-bg-surface shrink-0">
        <h1 className="text-h2 text-text-primary">Try JanMitra</h1>

        <div className="flex items-center gap-3">
          {/* Input mode toggle */}
          <fieldset
            aria-label="Input mode"
            className="flex items-center rounded-md border border-border bg-bg-elevated overflow-hidden m-0 p-0"
          >
            <ModeButton
              active={inputMode === "voice"}
              onClick={() => setInputMode("voice")}
              label="Voice"
              icon={<Mic size={14} aria-hidden />}
            />
            <ModeButton
              active={inputMode === "text"}
              onClick={() => setInputMode("text")}
              label="Text"
              icon={<Keyboard size={14} aria-hidden />}
            />
          </fieldset>

          {/* Pilot state selector */}
          <div className="relative">
            <label htmlFor="try-state" className="sr-only">
              Pilot state
            </label>
            <select
              id="try-state"
              value={pilotState}
              onChange={(e) => setPilotState(e.target.value)}
              className={cn(
                "h-8 rounded-md border border-border bg-bg-elevated px-3 pr-7 text-small text-text-primary",
                "appearance-none cursor-pointer font-medium",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]",
                "transition-colors duration-[80ms] hover:bg-bg-surface"
              )}
            >
              {Object.keys(STATE_CONFIGS).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          {/* Language dropdown — options depend on selected state */}
          <div className="relative">
            <label htmlFor="try-language" className="sr-only">
              Language
            </label>
            <select
              id="try-language"
              value={language.code}
              onChange={(e) => {
                const stateLangs = STATE_CONFIGS[pilotState]?.languages ?? LANGUAGES;
                const found = stateLangs.find((l) => l.code === e.target.value);
                if (found) setLanguage(found);
              }}
              className={cn(
                /* pr-7 off-scale justified: 28px reserves space for native select chevron */
                "h-8 rounded-md border border-border bg-bg-elevated px-3 pr-7 text-small text-text-primary",
                "appearance-none cursor-pointer",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]",
                "transition-colors duration-[80ms] hover:bg-bg-surface"
              )}
            >
              {(STATE_CONFIGS[pilotState]?.languages ?? LANGUAGES).map((l) => (
                <option key={l.code} value={l.code}>
                  {l.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </header>

      {/* Permission denied banner */}
      {permissionDenied && (
        <div
          role="alert"
          className="mx-6 mt-3 rounded-md border border-status-warn/40 bg-status-warn/10 px-3 py-2 text-small text-status-warn shrink-0"
        >
          Microphone access denied — switched to text mode. You can also type your question below.
        </div>
      )}

      {/* ── Main two-pane area ── */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left pane — 60% */}
        <div className="flex flex-col w-[60%] border-r border-border overflow-hidden">
          {/* Transcript */}
          <div className="flex-1 overflow-hidden">
            <TranscriptPane turns={turns} language={language.code} errorMessage={errorMessage} />
          </div>

          {/* Input area */}
          {inputMode === "voice" ? (
            <div className="shrink-0 border-t border-border bg-bg-surface">
              <VoiceRecorder
                onRecordStart={handleRecordStart}
                onRecordStop={handleRecordStop}
                onPermissionDenied={() => setPermissionDenied(true)}
                disabled={isBusy}
                isBusy={isBusy}
              />
            </div>
          ) : (
            <TextInput onSend={handleTextSend} disabled={isBusy} language={language.code} />
          )}
        </div>

        {/* Right pane — 40% */}
        <div className="flex flex-col w-[40%] overflow-hidden bg-bg-surface">
          <AgentTimeline events={events} conversationId={conversationId} />
        </div>
      </div>

      {/* ── Bottom counters strip ── */}
      <ConversationCounters state={counters} />
    </div>
  );
}

// ─── Sub-components ───────────────────────────────────────────────────────────

function ModeButton({
  active,
  onClick,
  label,
  icon,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  icon: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "flex items-center gap-1.5 px-3 h-8 text-small transition-colors duration-[80ms]",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--focus-ring)]",
        active
          ? "bg-accent text-accent-fg font-medium"
          : "text-text-secondary hover:text-text-primary hover:bg-bg-surface"
      )}
    >
      {icon}
      {label}
    </button>
  );
}
