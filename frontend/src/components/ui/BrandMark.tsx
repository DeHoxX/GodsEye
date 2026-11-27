import React from "react";

interface BrandMarkProps {
  compact?: boolean;
}

export const BrandMark: React.FC<BrandMarkProps> = ({ compact = false }) => {
  return (
    <div className="flex items-center gap-2.5 select-none">
      <div className="relative flex size-7 shrink-0 items-center justify-center rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] shadow-sm">
        <svg
          viewBox="0 0 24 24"
          className="size-4 text-[var(--accent-primary)]"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M2 12s3.8-6.5 10-6.5S22 12 22 12s-3.8 6.5-10 6.5S2 12 2 12Z" />
          <circle cx="12" cy="12" r="3.2" className="stroke-[var(--accent-lime)]" />
          <circle cx="12" cy="12" r="1.1" fill="var(--accent-lime)" stroke="none" />
        </svg>
      </div>
      {!compact && (
        <div className="flex items-baseline gap-1.5">
          <span className="font-mono text-xs font-semibold tracking-[0.14em] text-[var(--text-primary)] uppercase">
            GODSEYE
          </span>
          <span className="rounded-full border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono text-[9px] font-medium tracking-wider text-[var(--accent-lime)]">
            LIVE AI
          </span>
        </div>
      )}
    </div>
  );
};
