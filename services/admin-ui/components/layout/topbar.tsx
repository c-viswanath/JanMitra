"use client";

import { CommandPalette } from "@/components/command-palette/command-palette";
import { KbdHint } from "@/components/kbd-hint/kbd-hint";
import { HealthIndicator } from "@/components/layout/health-indicator";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useCommandPalette } from "@/lib/hooks/use-hotkeys";
import { ChevronRight, LogOut, User as UserIcon } from "lucide-react";
import type { Session } from "next-auth";
import { signOut } from "next-auth/react";

function getInitials(name?: string | null): string {
  if (!name) return "?";
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].charAt(0).toUpperCase();
  return (parts[0].charAt(0) + parts[parts.length - 1].charAt(0)).toUpperCase();
}

type TopbarUser = Session["user"];

export function Topbar({ user }: { user: TopbarUser }) {
  const { open, setOpen } = useCommandPalette();
  const initials = getInitials(user?.name);
  const district = (user as unknown as Record<string, string>)?.district ?? "Odisha";
  const block = (user as unknown as Record<string, string>)?.block;

  return (
    <>
      <header className="flex h-12 shrink-0 items-center border-b border-border bg-bg-surface px-4">
        {/* Left: scope breadcrumb */}
        <div className="flex items-center gap-1 text-small text-text-secondary mr-auto">
          <span>{district}</span>
          {block && (
            <>
              <ChevronRight size={12} className="text-text-muted" aria-hidden />
              <span>{block}</span>
            </>
          )}
        </div>

        {/* Center: CMD+K hint */}
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="flex items-center gap-2 rounded-md border border-border bg-bg-elevated px-3 py-1 text-small text-text-muted hover:border-border hover:text-text-secondary transition-colors duration-[80ms]"
          aria-label="Open command palette"
        >
          <KbdHint>K</KbdHint>
          <span>Quick jump</span>
        </button>

        {/* Right: health indicator + user menu */}
        <div className="ml-auto flex items-center gap-3">
          <HealthIndicator />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                className="flex h-8 w-8 items-center justify-center rounded-full bg-bg-elevated text-small font-semibold text-text-primary hover:bg-border transition-colors duration-[80ms]"
                aria-label={`User menu — ${user?.name ?? "Officer"}`}
              >
                {initials}
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-48">
              <div className="px-2 py-1.5">
                <p className="text-small font-medium text-text-primary truncate">
                  {user?.name ?? "Officer"}
                </p>
                <p className="text-nano text-text-muted truncate">{user?.email}</p>
              </div>
              <DropdownMenuSeparator />
              <DropdownMenuItem asChild>
                <a href="/settings/profile" className="flex items-center gap-2 cursor-pointer">
                  <UserIcon size={14} />
                  Profile
                </a>
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                className="flex items-center gap-2 text-status-error focus:text-status-error cursor-pointer"
                onClick={() => signOut({ callbackUrl: "/login" })}
              >
                <LogOut size={14} />
                Sign out
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>

      {/* Command palette — rendered here so it's available on all dashboard pages */}
      <CommandPalette open={open} onOpenChange={setOpen} />
    </>
  );
}
