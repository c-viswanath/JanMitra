"use client";

import { cn } from "@/lib/utils/cn";
import { Play, Square } from "lucide-react";
import { useRef, useState } from "react";

export type TurnRole = "user" | "assistant";

export interface ConversationTurn {
  id: string;
  role: TurnRole;
  text: string;
  timestamp: string; // HH:MM:SS
  audioUrl?: string; // TTS audio for assistant turns, or recorded user audio
  isLoading?: boolean;
  loadingState?: "transcribing" | "thinking" | "speaking";
}

interface TranscriptPaneProps {
  turns: ConversationTurn[];
  language: string;
  errorMessage?: string | null;
}

function AudioPlayer({ url }: { url: string }) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);

  function toggle() {
    if (!audioRef.current) return;
    if (playing) {
      audioRef.current.pause();
    } else {
      void audioRef.current.play();
    }
    setPlaying(!playing);
  }

  return (
    <div className="flex items-center gap-2 mt-1.5">
      {/* biome-ignore lint/a11y/useMediaCaption: audio is a TTS reading of the visible text above; captions would duplicate content */}
      <audio
        ref={audioRef}
        src={url}
        onEnded={() => setPlaying(false)}
        onPause={() => setPlaying(false)}
        className="hidden"
        aria-label="Audio response"
      />
      <button
        type="button"
        onClick={toggle}
        aria-label={playing ? "Pause audio" : "Play audio"}
        className={cn(
          "flex items-center gap-1.5 px-2 py-1 rounded-md border border-border",
          "bg-bg-elevated text-text-secondary text-nano",
          "hover:bg-bg-surface transition-colors duration-[80ms]",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]"
        )}
      >
        {playing ? <Square size={11} aria-hidden /> : <Play size={11} aria-hidden />}
        <span>{playing ? "Pause" : "Play"} audio</span>
      </button>
    </div>
  );
}

function LoadingSkeleton({ state }: { state: ConversationTurn["loadingState"] }) {
  const label =
    state === "transcribing" ? "transcribing…" : state === "thinking" ? "thinking…" : "speaking…";

  return (
    <div className="flex items-center gap-2 py-2">
      <div className="h-2 w-2 rounded-full bg-border animate-[pulse_1.4s_ease-in-out_infinite]" />
      <span className="text-text-muted text-[12px]">{label}</span>
    </div>
  );
}

export function TranscriptPane({ turns, errorMessage }: TranscriptPaneProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  return (
    <div className="flex flex-col h-full">
      {/* Header helper line */}
      <div className="px-4 py-3 border-b border-border shrink-0">
        <p className="text-small text-text-muted">
          Speak in Odia, Hindi, or English — I&apos;ll respond in the same language.
        </p>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
        {/* Error banner */}
        {errorMessage && (
          <div
            role="alert"
            className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-small text-status-error"
          >
            {errorMessage}
          </div>
        )}

        {turns.length === 0 && !errorMessage && (
          <div className="py-8 text-center">
            <p className="text-text-muted text-small">
              Hold the mic button and speak — or switch to text mode below.
            </p>
          </div>
        )}

        {turns.map((turn) => (
          <div
            key={turn.id}
            className={cn(
              "flex flex-col max-w-[80%] animate-[row-appear_120ms_ease-out]",
              turn.role === "user" ? "ml-auto items-end" : "mr-auto items-start"
            )}
          >
            {/* Loading skeleton in place of actual content */}
            {turn.isLoading && turn.loadingState ? (
              <LoadingSkeleton state={turn.loadingState} />
            ) : (
              <>
                <div
                  className={cn(
                    "rounded-lg px-3 py-2 text-small leading-relaxed",
                    turn.role === "user"
                      ? "bg-bg-elevated text-text-primary rounded-br-sm"
                      : "bg-bg-surface border border-border text-text-primary rounded-bl-sm"
                  )}
                >
                  {turn.text}
                </div>
                {turn.audioUrl && <AudioPlayer url={turn.audioUrl} />}
              </>
            )}
            <span className="mt-1 text-nano text-text-muted font-mono">{turn.timestamp}</span>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
