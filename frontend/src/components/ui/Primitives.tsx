import React from "react";
import { AlertCircle, Sparkles } from "lucide-react";

type CardProps = React.HTMLAttributes<HTMLDivElement> & {
  interactive?: boolean;
};

export const Card: React.FC<CardProps> = ({
  className = "",
  interactive = false,
  children,
  ...props
}) => (
  <div
    style={{ boxShadow: "var(--shadow-card)" }}
    className={[
      "rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-panel)] text-[var(--text-primary)] shadow-sm transition-colors duration-200",
      interactive
        ? "hover:border-[var(--accent-primary)]/60 hover:bg-[var(--bg-surface)]/80"
        : "",
      className,
    ].join(" ")}
    {...props}
  >
    {children}
  </div>
);

type ButtonVariant = "primary" | "secondary" | "outline" | "ghost";
type ButtonSize = "sm" | "md" | "lg" | "icon";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

export const Button: React.FC<ButtonProps> = ({
  variant = "primary",
  size = "md",
  className = "",
  children,
  ...props
}) => {
  const variantClasses: Record<ButtonVariant, string> = {
    primary:
      "bg-[var(--accent-primary)] text-[var(--text-on-accent)] font-semibold hover:bg-[var(--accent-bright)] border border-transparent",
    secondary:
      "bg-[var(--bg-surface)] text-[var(--text-primary)] hover:border-[var(--border-strong)] border border-[var(--border-subtle)]",
    outline:
      "bg-transparent text-[var(--text-primary)] border border-[var(--border-subtle)] hover:bg-[var(--bg-surface)]/70 hover:border-[var(--border-strong)]",
    ghost:
      "bg-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-surface)]/60 hover:text-[var(--text-primary)] border border-transparent",
  };

  const sizeClasses: Record<ButtonSize, string> = {
    sm: "h-7 px-2.5 text-xs rounded-[10px] gap-1.5",
    md: "h-8 px-2.5 text-xs rounded-[10px] gap-1.5",
    lg: "h-9 px-3.5 text-xs rounded-[10px] gap-1.5",
    icon: "size-8 p-0 rounded-[10px] justify-center",
  };

  return (
    <button
      className={[
        "inline-flex items-center justify-center font-semibold whitespace-nowrap transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed active:translate-y-px focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent-primary)]",
        variantClasses[variant],
        sizeClasses[size],
        className,
      ].join(" ")}
      {...props}
    >
      {children}
    </button>
  );
};

type BadgeTone = "emerald" | "lime" | "surface" | "outline";

interface BadgeProps {
  tone?: BadgeTone;
  className?: string;
  children: React.ReactNode;
}

export const Badge: React.FC<BadgeProps> = ({
  tone = "surface",
  className = "",
  children,
}) => {
  const toneClasses: Record<BadgeTone, string> = {
    emerald:
      "bg-[var(--accent-primary)] text-[var(--text-on-accent)] border-transparent font-semibold",
    lime:
      "bg-[var(--accent-bright)] text-[var(--text-on-accent)] border-transparent font-semibold",
    surface:
      "bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-subtle)]",
    outline:
      "bg-transparent text-[var(--text-secondary)] border-[var(--border-strong)]",
  };

  return (
    <span
      className={[
        "inline-flex h-5 items-center gap-1 rounded-full border px-2 font-mono text-[11px] leading-none whitespace-nowrap",
        toneClasses[tone],
        className,
      ].join(" ")}
    >
      {children}
    </span>
  );
};

export const AIDisclaimerBadge: React.FC<{ text?: string }> = ({
  text = "AI-generated description; may be inaccurate.",
}) => (
  <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-0.5 font-mono text-[11px] text-[var(--text-secondary)]">
    <Sparkles className="size-3 shrink-0 text-[var(--accent-primary)]" />
    <span>{text}</span>
  </span>
);

export const SectionEyebrow: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-panel)] px-3 py-1 font-mono text-[11px] font-medium tracking-widest text-[var(--text-secondary)] uppercase">
    {children}
  </span>
);

export const EmptyStateCard: React.FC<{
  icon: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ icon, title, description, action }) => (
  <div
    style={{ boxShadow: "var(--shadow-card)" }}
    className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-panel)]/70 px-6 py-12 text-center shadow-sm"
  >
    <div className="mb-3 flex size-10 items-center justify-center rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--accent-primary)]">
      {icon}
    </div>
    <h3 className="text-sm font-semibold text-[var(--text-primary)]">{title}</h3>
    <p className="mt-1 max-w-md text-xs leading-relaxed text-[var(--text-secondary)]">
      {description}
    </p>
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const ErrorBanner: React.FC<{ message: string; onDismiss?: () => void }> = ({
  message,
  onDismiss,
}) => (
  <div className="flex items-start justify-between gap-3 rounded-[14px] border border-[var(--accent-primary)]/50 bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--text-primary)]">
    <div className="flex items-start gap-2.5">
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-[var(--accent-bright)]" />
      <span>{message}</span>
    </div>
    {onDismiss && (
      <button
        type="button"
        onClick={onDismiss}
        className="font-mono text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
      >
        Dismiss
      </button>
    )}
  </div>
);

export const MetricTile: React.FC<{
  label: string;
  value: string | number;
  highlight?: boolean;
}> = ({ label, value, highlight = false }) => (
  <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 px-3 py-2">
    <div className="font-mono text-[10px] tracking-wider text-[var(--text-secondary)] uppercase">
      {label}
    </div>
    <div
      className={[
        "mt-0.5 font-mono text-sm font-semibold",
        highlight ? "text-[var(--accent-bright)]" : "text-[var(--text-primary)]",
      ].join(" ")}
    >
      {value}
    </div>
  </div>
);
