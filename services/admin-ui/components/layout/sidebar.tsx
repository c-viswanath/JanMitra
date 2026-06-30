"use client";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils/cn";
import {
  AlertTriangle,
  BarChart2,
  ChevronsLeft,
  ChevronsRight,
  FileText,
  HelpCircle,
  Home,
  MessageSquare,
  Play,
  Settings,
  Shield,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

type NavItem = {
  label: string;
  href: string;
  icon: React.ComponentType<{ size?: number; className?: string }>;
  badge?: number;
};

const primaryNav: NavItem[] = [
  { label: "Home", href: "/home", icon: Home },
  { label: "Conversations", href: "/conversations", icon: MessageSquare },
  { label: "Grievances", href: "/grievances", icon: FileText },
  { label: "SLA", href: "/sla", icon: AlertTriangle },
  { label: "Evals", href: "/evals", icon: BarChart2 },
  { label: "Audit", href: "/audit", icon: Shield },
  { label: "Try", href: "/try", icon: Play },
];

const secondaryNav: NavItem[] = [
  { label: "Settings", href: "/settings", icon: Settings },
  { label: "Help", href: "/help", icon: HelpCircle },
];

function NavLink({
  item,
  collapsed,
  active,
}: {
  item: NavItem;
  collapsed: boolean;
  active: boolean;
}) {
  const Icon = item.icon;

  const linkContent = (
    <Link
      href={item.href}
      className={cn(
        "relative flex items-center gap-3 rounded-md px-3 py-2 text-small transition-colors duration-[80ms]",
        active
          ? "bg-accent-soft text-accent before:absolute before:left-0 before:top-1/2 before:-translate-y-1/2 before:h-4 before:w-0.5 before:rounded-r before:bg-accent"
          : "text-text-secondary hover:bg-bg-elevated hover:text-text-primary"
      )}
      aria-current={active ? "page" : undefined}
    >
      <Icon size={16} className="shrink-0" />
      {!collapsed && <span className="truncate">{item.label}</span>}
      {!collapsed && item.badge != null && item.badge > 0 && (
        <span
          className="ml-auto flex h-4 min-w-4 items-center justify-center rounded-full bg-status-error px-1 text-nano font-semibold text-bg-base"
          aria-label={`${item.badge} items`}
        >
          {item.badge}
        </span>
      )}
    </Link>
  );

  if (collapsed) {
    return (
      <Tooltip>
        <TooltipTrigger asChild>{linkContent}</TooltipTrigger>
        <TooltipContent side="right">
          {item.label}
          {item.badge != null && item.badge > 0 ? ` (${item.badge})` : ""}
        </TooltipContent>
      </Tooltip>
    );
  }

  return linkContent;
}

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const pathname = usePathname();

  const isActive = (href: string) =>
    href === "/home" ? pathname === href : pathname.startsWith(href);

  return (
    <aside
      className={cn(
        "flex h-full flex-col border-r border-border bg-bg-surface transition-all duration-[200ms] shrink-0",
        collapsed ? "w-16" : "w-[220px]"
      )}
      aria-label="Main navigation"
    >
      {/* Brand mark */}
      <div className="flex h-12 items-center border-b border-border px-3">
        {collapsed ? (
          <span className="w-full text-center text-[14px] font-semibold text-accent">J</span>
        ) : (
          <span className="text-[14px] font-semibold tracking-wide text-accent">JanMitra</span>
        )}
      </div>

      {/* Primary nav */}
      <nav className="flex-1 overflow-y-auto px-2 py-3 space-y-0.5" aria-label="Primary">
        {primaryNav.map((item) => (
          <NavLink key={item.href} item={item} collapsed={collapsed} active={isActive(item.href)} />
        ))}
      </nav>

      {/* Separator — decorative only, not interactive */}
      {/* biome-ignore lint/a11y/useFocusableInteractive: decorative separator */}
      <div className="mx-2 border-t border-border-soft" role="separator" aria-hidden="true" />

      {/* Secondary nav */}
      <nav className="px-2 py-3 space-y-0.5" aria-label="Secondary">
        {secondaryNav.map((item) => (
          <NavLink key={item.href} item={item} collapsed={collapsed} active={isActive(item.href)} />
        ))}
      </nav>

      {/* Collapse toggle */}
      <div className="border-t border-border px-2 py-3">
        <button
          type="button"
          onClick={() => setCollapsed((c) => !c)}
          className={cn(
            "flex w-full items-center gap-3 rounded-md px-3 py-2 text-small text-text-muted",
            "hover:bg-bg-elevated hover:text-text-secondary transition-colors duration-[80ms]"
          )}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {collapsed ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
          {!collapsed && <span>Collapse</span>}
        </button>
      </div>
    </aside>
  );
}
