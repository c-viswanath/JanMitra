import { requireOfficer } from "@/lib/auth/middleware";
import { headers } from "next/headers";
import Link from "next/link";

// ---------------------------------------------------------------------------
// Secondary nav links for /settings
// ---------------------------------------------------------------------------

interface NavItem {
  href: string;
  label: string;
  adminOnly: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { href: "/settings/profile", label: "Profile", adminOnly: false },
  { href: "/settings/officers", label: "Officers", adminOnly: true },
  { href: "/settings/guardrails", label: "Guardrails", adminOnly: true },
  { href: "/settings/keys", label: "Keys", adminOnly: true },
];

export default async function SettingsLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const officer = await requireOfficer();
  const isAdmin = officer.role === "admin" || officer.role === "supervisor";

  // Determine current path from headers (Next.js 15 server component approach)
  const headersList = await headers();
  const pathname = headersList.get("x-invoke-path") ?? "";

  const visibleItems = NAV_ITEMS.filter((item) => !item.adminOnly || isAdmin);

  return (
    <div className="mx-auto max-w-7xl px-8 py-6">
      <h1 className="text-h1 text-text-primary mb-6">Settings</h1>

      <div className="flex gap-8">
        {/* Secondary nav */}
        <nav className="w-48 shrink-0" aria-label="Settings navigation">
          <ul className="space-y-0.5">
            {visibleItems.map((item) => {
              const isActive = pathname.startsWith(item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    className={[
                      "flex items-center rounded-md px-3 py-1.5 text-small transition-colors duration-[80ms]",
                      isActive
                        ? "bg-[var(--accent-soft)] text-accent font-medium"
                        : "text-text-secondary hover:bg-bg-elevated hover:text-text-primary",
                    ].join(" ")}
                    aria-current={isActive ? "page" : undefined}
                  >
                    {item.label}
                    {item.adminOnly && (
                      <span className="ml-auto font-mono text-nano text-text-muted uppercase tracking-wider">
                        admin
                      </span>
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>

        {/* Content area */}
        <div className="flex-1 min-w-0">{children}</div>
      </div>
    </div>
  );
}
