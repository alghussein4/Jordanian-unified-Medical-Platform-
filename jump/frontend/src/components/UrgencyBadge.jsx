/**
 * UrgencyBadge — displays a coloured urgency chip.
 * urgency: "routine" | "urgent" | "critical"
 */
export default function UrgencyBadge({ urgency, size = "sm", pulse = true }) {
  if (!urgency || urgency === "routine") {
    return (
      <span className={`inline-flex items-center gap-1 rounded-full font-medium border
        ${size === "sm" ? "px-2 py-0.5 text-[0.65rem]" : "px-3 py-1 text-xs"}
        bg-[color-mix(in_oklch,var(--color-success)_14%,var(--color-surface))]
        text-[var(--color-success)]
        border-[color-mix(in_oklch,var(--color-success)_30%,transparent)]`}>
        <span className="w-1.5 h-1.5 rounded-full bg-[var(--color-success)]" />
        Routine
      </span>
    );
  }

  if (urgency === "urgent") {
    return (
      <span className={`inline-flex items-center gap-1 rounded-full font-medium border
        ${size === "sm" ? "px-2 py-0.5 text-[0.65rem]" : "px-3 py-1 text-xs"}
        bg-[color-mix(in_oklch,var(--color-warning,#f59e0b)_14%,var(--color-surface))]
        text-[var(--color-warning,#d97706)]
        border-[color-mix(in_oklch,var(--color-warning,#f59e0b)_30%,transparent)]`}>
        <span className="w-1.5 h-1.5 rounded-full bg-[var(--color-warning,#f59e0b)]" />
        Urgent
      </span>
    );
  }

  return (
    <span className={`inline-flex items-center gap-1 rounded-full font-medium border
      ${size === "sm" ? "px-2 py-0.5 text-[0.65rem]" : "px-3 py-1 text-xs"}
      bg-[color-mix(in_oklch,var(--color-danger)_14%,var(--color-surface))]
      text-[var(--color-danger)]
      border-[color-mix(in_oklch,var(--color-danger)_30%,transparent)]`}>
      <span className={`w-1.5 h-1.5 rounded-full bg-[var(--color-danger)] ${pulse ? "animate-pulse" : ""}`} />
      Critical
    </span>
  );
}
