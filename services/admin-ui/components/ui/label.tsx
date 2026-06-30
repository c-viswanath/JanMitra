import { cn } from "@/lib/utils/cn";
import * as LabelPrimitive from "@radix-ui/react-label";

export function Label({
  className,
  ...props
}: React.ComponentPropsWithoutRef<typeof LabelPrimitive.Root>) {
  return (
    <LabelPrimitive.Root
      className={cn(
        "text-small font-medium text-text-secondary",
        "peer-disabled:cursor-not-allowed peer-disabled:opacity-40",
        className
      )}
      {...props}
    />
  );
}
