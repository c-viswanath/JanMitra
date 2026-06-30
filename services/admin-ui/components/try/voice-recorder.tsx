"use client";

import { cn } from "@/lib/utils/cn";
import { Mic } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

interface VoiceRecorderProps {
  /** Optional conversation ID — used by the parent to correlate audio uploads. */
  conversationId?: string | null;
  onRecordStart: () => void;
  /** Called with the audio blob when the recording stops */
  onRecordStop: (blob: Blob, t0: number) => void;
  onPermissionDenied: () => void;
  disabled?: boolean;
  /** True while the parent is awaiting the voice-gateway round-trip.
   *  Drives the visible "Processing…" state. Reset to false by the parent
   *  on success OR failure so the button returns to idle. */
  isBusy?: boolean;
}

// Internal state covers only what THIS component owns. "Processing" is a view
// derived from the parent's isBusy prop — otherwise the button stays stuck
// forever if the parent never tells us the round-trip finished.
type RecorderState = "idle" | "recording";

const WAVEFORM_BARS = [
  { key: "b0", delay: "0s" },
  { key: "b1", delay: "0.15s" },
  { key: "b2", delay: "0.30s" },
  { key: "b3", delay: "0.45s" },
] as const;

function WaveformBars({ active }: { active: boolean }) {
  return (
    <div className="flex items-end justify-center gap-[3px] h-5 w-8" aria-hidden>
      {WAVEFORM_BARS.map(({ key, delay }) => (
        <div
          key={key}
          className={cn(
            "w-[4px] rounded-full bg-accent-fg transition-all",
            active ? "animate-[waveform-bar_0.8s_ease-in-out_infinite]" : "h-[4px] opacity-60"
          )}
          style={active ? { animationDelay: delay, minHeight: "4px" } : {}}
        />
      ))}
    </div>
  );
}

export function VoiceRecorder({
  onRecordStart,
  onRecordStop,
  onPermissionDenied,
  disabled = false,
  isBusy = false,
}: VoiceRecorderProps) {
  const [state, setState] = useState<RecorderState>("idle");
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const t0Ref = useRef<number>(0);
  const streamRef = useRef<MediaStream | null>(null);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (streamRef.current) {
        for (const t of streamRef.current.getTracks()) t.stop();
      }
    };
  }, []);

  const startRecording = useCallback(async () => {
    if (state !== "idle" || disabled) return;
    t0Ref.current = performance.now();

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      onPermissionDenied();
      return;
    }

    streamRef.current = stream;
    chunksRef.current = [];

    const mr = new MediaRecorder(stream, {
      mimeType: MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : "audio/webm",
    });

    mr.ondataavailable = (e) => {
      if (e.data.size > 0) chunksRef.current.push(e.data);
    };

    mr.onstop = () => {
      const blob = new Blob(chunksRef.current, { type: mr.mimeType });
      for (const t of stream.getTracks()) t.stop();
      streamRef.current = null;
      // Back to idle immediately — the visible "Processing…" state is
      // driven by the parent's isBusy prop, which it owns and resets on
      // both success and error paths.
      setState("idle");
      onRecordStop(blob, t0Ref.current);
    };

    mr.start(100); // collect every 100ms
    mediaRecorderRef.current = mr;
    setState("recording");
    onRecordStart();
  }, [state, disabled, onRecordStart, onRecordStop, onPermissionDenied]);

  const stopRecording = useCallback(() => {
    if (state !== "recording") return;
    mediaRecorderRef.current?.stop();
    mediaRecorderRef.current = null;
  }, [state]);

  // Click-to-toggle: tap to start, tap again to stop. Hold-to-talk was prone
  // to mis-triggers — a stray pointer-down would fire the model when the
  // citizen wasn't actually intending to record.
  function handleToggle() {
    if (state === "idle") void startRecording();
    else if (state === "recording") stopRecording();
  }

  // Keyboard: space / Enter toggles too (already idempotent with handleToggle).
  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === " " || e.key === "Enter") {
      e.preventDefault();
      handleToggle();
    }
  }

  const isRecording = state === "recording";
  // Processing = parent is mid-round-trip AND we're not in the active
  // recording state (a freshly-started recording shouldn't render as
  // "Processing…" just because some other thing set isBusy).
  const isProcessing = isBusy && !isRecording;

  const buttonLabel = isRecording
    ? "Stop recording and send"
    : isProcessing
      ? "Processing…"
      : "Start recording";

  return (
    <div className="flex flex-col items-center gap-3 py-6">
      {/* Big mic button — the ONLY accent-colored element on screen */}
      <button
        type="button"
        aria-label={buttonLabel}
        aria-pressed={isRecording}
        disabled={disabled || isProcessing}
        onClick={handleToggle}
        onKeyDown={handleKeyDown}
        className={cn(
          "relative flex items-center justify-center rounded-full",
          "w-16 h-16 cursor-pointer select-none",
          "bg-accent text-accent-fg",
          "transition-all duration-[80ms]",
          "focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[var(--focus-ring)]",
          "disabled:opacity-40 disabled:cursor-not-allowed",
          // Subtle size change on press — no scale bounce
          isRecording && "ring-4 ring-accent/30 ring-offset-2 ring-offset-bg-base"
        )}
      >
        {isRecording ? <WaveformBars active /> : <Mic size={24} aria-hidden />}
      </button>

      <span className="text-small text-text-muted">
        {isRecording
          ? "Recording — tap to stop and send"
          : isProcessing
            ? "Processing…"
            : "Tap to start recording"}
      </span>
    </div>
  );
}
