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
    className={[
      "rounded-xl border border-border bg-card text-card-foreground shadow-sm transition-colors duration-200",
      interactive ? "hover:border-brand-accent/60 hover:bg-card-elevated/70" : "",
      className,
    ].join(" ")}
    {...props}
  >
    {children}
  </div>
);

type ButtonVariant = "primary" | "secondary" | "outline" | "ghost" | "destructive";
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
      "bg-brand-accent text-brand-accent-ink font-semibold hover:bg-brand-accent-hover border border-transparent",
    secondary:
      "bg-secondary text-foreground hover:bg-hover border border-line",
    outline:
      "border border-border bg-background text-foreground hover:bg-muted dark:border-input dark:bg-input/30 dark:hover:bg-input/50",
    ghost:
      "bg-transparent text-muted-foreground hover:bg-muted hover:text-foreground border border-transparent",
    destructive:
      "bg-[var(--status-error-bg)] text-destructive hover:opacity-90 border border-[var(--status-error-border)]",
  };

  const sizeClasses: Record<ButtonSize, string> = {
    sm: "h-7 px-2.5 text-xs rounded-lg gap-1.5",
    md: "h-8 px-2.5 text-xs rounded-lg gap-1.5",
    lg: "h-9 px-3.5 text-xs rounded-lg gap-1.5",
    icon: "size-8 p-0 rounded-lg justify-center",
  };

  return (
    <button
      className={[
        "inline-flex items-center justify-center font-semibold whitespace-nowrap transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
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

type BadgeTone = "success" | "accent" | "surface" | "outline" | "destructive";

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
    success:
      "border-[var(--status-success-border)] bg-[var(--status-success-bg)] text-[var(--status-success)] font-semibold",
    accent:
      "bg-brand-accent text-brand-accent-ink border-transparent font-semibold",
    surface:
      "bg-secondary text-foreground border-line",
    outline:
      "bg-transparent text-muted-foreground border-line-strong",
    destructive:
      "border-[var(--status-error-border)] bg-[var(--status-error-bg)] text-destructive font-semibold",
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
  <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-0.5 font-mono text-[11px] text-muted-foreground">
    <Sparkles className="size-3 shrink-0 text-rust dark:text-brand-accent" />
    <span>{text}</span>
  </span>
);

export const SectionEyebrow: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <span className="inline-flex items-center rounded-full border border-line bg-surface dark:border-white/10 dark:bg-[#161618] px-3.5 py-1 font-mono text-[11px] font-semibold tracking-widest text-text-muted dark:text-muted-foreground uppercase">
    {children}
  </span>
);

export const EmptyStateCard: React.FC<{
  icon: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ icon, title, description, action }) => (
  <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-border/80 bg-card/40 px-6 py-12 text-center shadow-sm">
    <div className="mb-3 flex size-10 items-center justify-center rounded-lg border border-line bg-surface text-muted-foreground">
      {icon}
    </div>
    <h3 className="text-sm font-semibold text-foreground">{title}</h3>
    <p className="mt-1 max-w-md text-xs leading-relaxed text-muted-foreground">
      {description}
    </p>
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const ErrorBanner: React.FC<{ message: string; onDismiss?: () => void }> = ({
  message,
  onDismiss,
}) => (
  <div
    role="alert"
    className="flex items-start justify-between gap-3 rounded-xl border border-destructive/50 bg-[var(--status-error-bg)] px-4 py-3 text-xs text-destructive"
  >
    <div className="flex items-start gap-2.5">
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" />
      <span className="font-medium">{message}</span>
    </div>
    {onDismiss && (
      <button
        type="button"
        onClick={onDismiss}
        className="font-mono text-[11px] text-destructive underline-offset-4 hover:underline cursor-pointer"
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
  <div className="rounded-lg border border-border bg-surface px-3 py-2">
    <div className="font-mono text-[10px] tracking-wider text-muted-foreground uppercase">
      {label}
    </div>
    <div
      className={[
        "mt-0.5 font-mono text-sm font-semibold",
        highlight ? "text-rust dark:text-brand-accent" : "text-foreground",
      ].join(" ")}
    >
      {value}
    </div>
  </div>
);
