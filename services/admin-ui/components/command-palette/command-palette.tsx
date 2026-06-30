"use client";

import { Dialog, DialogContent } from "@/components/ui/dialog";
import { cn } from "@/lib/utils/cn";
import { Command } from "cmdk";
import { Search } from "lucide-react";
import { useEffect, useState } from "react";

interface SearchResult {
  id: string;
  type: "conversation" | "grievance" | "citizen" | "scheme";
  label: string;
  meta?: string;
  href: string;
}

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const TYPE_LABELS: Record<SearchResult["type"], string> = {
  conversation: "Conversation",
  grievance: "Grievance",
  citizen: "Citizen",
  scheme: "Scheme",
};

export function CommandPalette({ open, onOpenChange }: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);

  // Debounced search
  useEffect(() => {
    if (!query.trim()) {
      setResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const res = await fetch(`/api/search?q=${encodeURIComponent(query.trim())}`);
        if (res.ok) {
          const data = await res.json();
          setResults(data.results ?? []);
        }
      } catch {
        // silently ignore network errors in palette
      } finally {
        setLoading(false);
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [query]);

  function handleClose() {
    setQuery("");
    setResults([]);
    onOpenChange(false);
  }

  return (
    <Dialog open={open} onOpenChange={(v) => !v && handleClose()}>
      <DialogContent
        className={cn(
          "max-w-lg overflow-hidden p-0",
          "[&>button]:hidden" // hide default X button; Escape closes
        )}
        aria-label="Command palette"
      >
        <Command className="bg-bg-elevated text-text-primary" shouldFilter={false}>
          {/* Search input */}
          <div className="flex items-center border-b border-border px-3">
            <Search size={14} className="mr-2 shrink-0 text-text-muted" aria-hidden />
            <Command.Input
              value={query}
              onValueChange={setQuery}
              placeholder="Search grievances, conversations, citizens, schemes…"
              className={cn(
                "flex h-10 w-full bg-transparent py-3",
                "text-small text-text-primary placeholder:text-text-muted",
                "focus:outline-none"
              )}
            />
          </div>

          {/* Results */}
          <Command.List className="max-h-64 overflow-y-auto p-2">
            {loading && (
              <Command.Loading>
                <div className="px-2 py-6 text-center text-small text-text-muted">Searching…</div>
              </Command.Loading>
            )}

            {!loading && query && results.length === 0 && (
              <Command.Empty>
                <div className="px-2 py-6 text-center text-small text-text-muted">
                  No results for &ldquo;{query}&rdquo;
                </div>
              </Command.Empty>
            )}

            {results.length > 0 && (
              <Command.Group>
                {results.map((result) => (
                  <Command.Item
                    key={result.id}
                    value={result.id}
                    onSelect={() => {
                      handleClose();
                      window.location.href = result.href;
                    }}
                    className={cn(
                      "flex items-center gap-3 rounded-sm px-2 py-2",
                      "text-small text-text-primary cursor-pointer",
                      "aria-selected:bg-bg-base",
                      "transition-colors duration-[80ms]"
                    )}
                  >
                    <span className="text-nano font-semibold uppercase tracking-wider text-text-muted w-20 shrink-0">
                      {TYPE_LABELS[result.type]}
                    </span>
                    <span className="flex-1 truncate">{result.label}</span>
                    {result.meta && (
                      <span className="text-nano text-text-muted font-mono shrink-0">
                        {result.meta}
                      </span>
                    )}
                  </Command.Item>
                ))}
              </Command.Group>
            )}

            {/* Hint when empty */}
            {!query && (
              <div className="px-2 py-4 text-center text-small text-text-muted">
                Type to search across conversations, grievances, citizens, and schemes.
              </div>
            )}
          </Command.List>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
