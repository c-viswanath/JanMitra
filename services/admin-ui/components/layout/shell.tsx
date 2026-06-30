import { cn } from "@/lib/utils/cn";

export function Shell({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return <div className={cn("mx-auto max-w-7xl px-8 py-6", className)}>{children}</div>;
}
