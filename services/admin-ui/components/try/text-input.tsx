"use client";

import { cn } from "@/lib/utils/cn";
import { Send } from "lucide-react";
import { useRef, useState } from "react";

interface TextInputProps {
  onSend: (text: string) => void;
  disabled?: boolean;
  language: string;
}

function autoResize(ta: HTMLTextAreaElement) {
  ta.style.height = "auto";
  ta.style.height = `${Math.min(ta.scrollHeight, 120)}px`;
}

export function TextInput({ onSend, disabled, language }: TextInputProps) {
  const [value, setValue] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  function handleChange(e: React.ChangeEvent<HTMLTextAreaElement>) {
    setValue(e.target.value);
    autoResize(e.target);
  }

  function submit() {
    const trimmed = value.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setValue("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      submit();
    }
  }

  const placeholder =
    language === "or"
      ? "ଆପଣଙ୍କ ପ୍ରଶ୍ନ ଟାଇପ୍ କରନ୍ତୁ…"
      : language === "hi"
        ? "अपना सवाल टाइप करें…"
        : "Type your question…";

  return (
    <div className="flex items-end gap-2 p-4 border-t border-border bg-bg-surface">
      <label htmlFor="try-text-input" className="sr-only">
        Your message
      </label>
      <textarea
        id="try-text-input"
        ref={textareaRef}
        value={value}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        placeholder={placeholder}
        disabled={disabled}
        rows={1}
        className={cn(
          "flex-1 resize-none rounded-md border border-border bg-bg-elevated",
          "px-3 py-2 text-small text-text-primary placeholder:text-text-muted",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]",
          "disabled:opacity-40 disabled:cursor-not-allowed",
          "transition-colors duration-[80ms] leading-relaxed",
          "min-h-[36px] max-h-[120px] overflow-y-auto"
        )}
        aria-label="Message input"
      />
      <button
        type="button"
        onClick={submit}
        disabled={disabled || !value.trim()}
        aria-label="Send message (Cmd+Enter)"
        className={cn(
          "h-9 w-9 flex items-center justify-center rounded-md",
          "bg-accent text-accent-fg",
          "hover:bg-accent-hover transition-colors duration-[80ms]",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]",
          "disabled:opacity-40 disabled:cursor-not-allowed shrink-0"
        )}
      >
        <Send size={15} aria-hidden />
      </button>
      <span className="sr-only">Press Cmd+Enter to send</span>
    </div>
  );
}
