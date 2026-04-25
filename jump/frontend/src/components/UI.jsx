import { Link } from "react-router-dom";
import { Icon } from "./Icons";

export function Card({ className = "", children, padded = true, ...rest }) {
  return (
    <div
      className={`rounded-2xl border border-border bg-surface shadow-glow ${padded ? "p-5" : ""} ${className}`}
      {...rest}
    >
      {children}
    </div>
  );
}

export function Button({
  children,
  variant = "primary",
  size = "md",
  as,
  to,
  disabled,
  ...props
}) {
  const sizes = {
    sm: "px-3 py-1.5 text-sm",
    md: "px-4 py-2 text-sm",
    lg: "px-5 py-3 text-base",
  };
  const variants = {
    primary:
      "bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90",
    secondary:
      "bg-elevated text-text border border-border hover:border-[color-mix(in_oklch,var(--color-primary)_60%,var(--color-border))]",
    ghost: "bg-transparent text-text hover:bg-elevated",
    danger:
      "bg-[var(--color-danger)] text-white hover:opacity-90",
    success:
      "bg-[var(--color-success)] text-[var(--color-primary-fg)] hover:opacity-90",
  };
  const cls = `inline-flex items-center gap-2 justify-center rounded-xl font-medium transition disabled:opacity-50 disabled:cursor-not-allowed ${sizes[size]} ${variants[variant]} ${props.className || ""}`;
  if (to) return <Link to={to} className={cls}>{children}</Link>;
  if (as === "a")
    return (
      <a className={cls} {...props}>
        {children}
      </a>
    );
  return (
    <button className={cls} disabled={disabled} {...props}>
      {children}
    </button>
  );
}

const TONE = {
  info:    "bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)] border-[color-mix(in_oklch,var(--color-primary)_28%,transparent)]",
  success: "bg-[color-mix(in_oklch,var(--color-success)_18%,var(--color-surface))] text-[var(--color-success)] border-[color-mix(in_oklch,var(--color-success)_28%,transparent)]",
  warning: "bg-[color-mix(in_oklch,var(--color-warning)_18%,var(--color-surface))] text-[var(--color-warning)] border-[color-mix(in_oklch,var(--color-warning)_28%,transparent)]",
  danger:  "bg-[color-mix(in_oklch,var(--color-danger)_18%,var(--color-surface))]  text-[var(--color-danger)]  border-[color-mix(in_oklch,var(--color-danger)_28%,transparent)]",
  critical:"bg-[color-mix(in_oklch,var(--color-critical)_22%,var(--color-surface))] text-[var(--color-critical)] border-[color-mix(in_oklch,var(--color-critical)_30%,transparent)]",
  muted:   "bg-elevated text-muted border-border",
};

export function Badge({ tone = "muted", className = "", children }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[0.72rem] uppercase tracking-wider font-semibold ${TONE[tone] || TONE.muted} ${className}`}
    >
      {children}
    </span>
  );
}

const BLOOD_TONE = {
  "O+": "tone-o", "O-": "tone-o", "A+": "tone-a", "A-": "tone-a",
  "B+": "tone-b", "B-": "tone-b", "AB+": "tone-ab", "AB-": "tone-ab",
};

const BLOOD_COLOR_STR = {
  "tone-o":  "oklch(0.66 0.22 28)",
  "tone-a":  "oklch(0.74 0.16 75)",
  "tone-b":  "oklch(0.74 0.15 158)",
  "tone-ab": "oklch(0.7 0.18 305)",
};

export function BloodPill({ type }) {
  const tone = BLOOD_TONE[type] || "tone-o";
  const c = BLOOD_COLOR_STR[tone];
  return (
    <span
      className="inline-flex items-center justify-center rounded-md mono font-bold text-[0.78rem] px-2 py-0.5 border"
      style={{
        color: c,
        background: `color-mix(in oklch, ${c} 16%, var(--color-surface))`,
        borderColor: `color-mix(in oklch, ${c} 32%, transparent)`,
      }}
    >
      {type}
    </span>
  );
}

export function StatCard({ icon: IconCmp, label, value, sub, tone = "info" }) {
  return (
    <Card>
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs uppercase tracking-wider text-muted">{label}</p>
          <p className="mt-2 text-3xl font-bold display">{value}</p>
          {sub && <p className="mt-1 text-xs text-muted">{sub}</p>}
        </div>
        {IconCmp && (
          <span
            className={`rounded-xl p-2 ${TONE[tone]} border`}
            aria-hidden
          >
            <IconCmp />
          </span>
        )}
      </div>
    </Card>
  );
}

export function PageHeader({ title, subtitle, right }) {
  return (
    <header className="mb-6 flex items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl md:text-3xl font-semibold display">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {right && <div className="shrink-0">{right}</div>}
    </header>
  );
}

export function Empty({ title = "Nothing here yet", sub }) {
  return (
    <Card className="text-center text-muted">
      <p className="font-semibold display text-text">{title}</p>
      {sub && <p className="mt-1 text-sm">{sub}</p>}
    </Card>
  );
}

export function LoadingBlock({ label = "Loading…" }) {
  return (
    <div className="flex items-center gap-3 text-muted">
      <span className="inline-block h-3 w-3 rounded-full bg-[var(--color-primary)] animate-pulse" />
      <span>{label}</span>
    </div>
  );
}
