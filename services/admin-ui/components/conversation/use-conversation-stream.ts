"use client";

import type { ConversationTurn } from "@/lib/api/conversations";
import { useCallback, useEffect, useRef } from "react";

const BACKOFF_BASE_MS = 1_000;
const BACKOFF_MAX_MS = 10_000;

interface UseConversationStreamOptions {
  enabled?: boolean;
  onEvent: (turn: ConversationTurn) => void;
  onError?: (e: Event) => void;
}

/**
 * Subscribes to GET /api/proxy/orchestrator/conversations/{id}/stream via EventSource.
 * Reconnects with exponential backoff (max 10s) on close or error.
 * Cleans up on unmount.
 */
export function useConversationStream(
  conversationId: string | null,
  { enabled = true, onEvent, onError }: UseConversationStreamOptions
): void {
  const onEventRef = useRef(onEvent);
  const onErrorRef = useRef(onError);
  onEventRef.current = onEvent;
  onErrorRef.current = onError;

  const retryCountRef = useRef(0);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const sourceRef = useRef<EventSource | null>(null);

  const cleanup = useCallback(() => {
    if (sourceRef.current) {
      sourceRef.current.close();
      sourceRef.current = null;
    }
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const connect = useCallback(() => {
    if (!conversationId || typeof EventSource === "undefined") return;

    const url = `/api/proxy/orchestrator/conversations/${conversationId}/stream`;
    const source = new EventSource(url);
    sourceRef.current = source;

    source.onmessage = (e) => {
      retryCountRef.current = 0; // reset backoff on successful message
      try {
        const data = JSON.parse(e.data as string) as ConversationTurn;
        onEventRef.current(data);
      } catch {
        // Silently ignore malformed SSE payloads
      }
    };

    source.onerror = (e) => {
      onErrorRef.current?.(e);
      source.close();
      sourceRef.current = null;

      // Exponential backoff: 1s, 2s, 4s, 8s, capped at 10s
      const delay = Math.min(BACKOFF_BASE_MS * 2 ** retryCountRef.current, BACKOFF_MAX_MS);
      retryCountRef.current += 1;
      timerRef.current = setTimeout(() => {
        timerRef.current = null;
        connect();
      }, delay);
    };
  }, [conversationId]);

  useEffect(() => {
    if (!enabled || !conversationId) return cleanup;

    retryCountRef.current = 0;
    connect();
    return cleanup;
  }, [conversationId, enabled, connect, cleanup]);
}
