import type { ReactNode } from "react";
import { ChevronDown } from "lucide-react";

/** A Card-styled disclosure for a secondary section of a dense page — the same visual frame
 * as Card, but collapsible via native <details> rather than JS state. */
export function CollapsibleSection({
  title,
  defaultOpen = false,
  children,
}: {
  title: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <details
      className="group/collapsible rounded-xl bg-card text-card-foreground ring-1 ring-foreground/10"
      open={defaultOpen}
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-4 text-base font-medium">
        {title}
        <ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform group-open/collapsible:rotate-180" />
      </summary>
      <div className="px-4 pb-4 text-sm">{children}</div>
    </details>
  );
}
