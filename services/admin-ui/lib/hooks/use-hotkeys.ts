"use client";

import { useEffect, useState } from "react";

/**
 * Listens for CMD+K (or Ctrl+K on Windows/Linux) to toggle the command palette.
 * Returns { open, setOpen } for use in Topbar + CommandPalette.
 */
export function useCommandPalette() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      // CMD+K or Ctrl+K
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setOpen((v) => !v);
      }
      // ESC to close
      if (e.key === "Escape") {
        setOpen(false);
      }
      // "/" to focus search (only when not in an input/textarea)
      if (
        e.key === "/" &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "TEXTAREA"
      ) {
        e.preventDefault();
        setOpen(true);
      }
    }
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, []);

  return { open, setOpen };
}

/**
 * Generic hotkey registration for J/K row navigation and other single-key shortcuts.
 * Returns true while the key is held, false otherwise.
 */
export function useHotkey(key: string, handler: (e: KeyboardEvent) => void) {
  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      // Ignore when typing in form inputs
      const tag = (document.activeElement as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === key) handler(e);
    }
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [key, handler]);
}
