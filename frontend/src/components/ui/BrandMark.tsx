import React from "react";

interface BrandMarkProps {
  compact?: boolean;
}

/** Minimal geometric hexagon-eye mark matching Arch-Nemesis BrandMark geometry and palette. */
export const BrandMark: React.FC<BrandMarkProps> = ({ compact = false }) => {
  return (
    <div className="inline-flex items-center gap-2.5 select-none">
      <svg
        width="18"
        height="20"
        viewBox="0 0 28 28"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="shrink-0 text-brand-accent"
        aria-hidden="true"
      >
        <path
          d="M14 2L24.5 8V20L14 26L3.5 20V8L14 2Z"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinejoin="round"
          className="opacity-70"
        />
        <path
          d="M7.5 14C9.5 10.6 11.7 9 14 9C16.3 9 18.5 10.6 20.5 14C18.5 17.4 16.3 19 14 19C11.7 19 9.5 17.4 7.5 14Z"
          stroke="currentColor"
          strokeWidth="1.3"
          strokeLinejoin="round"
          className="opacity-85"
        />
        <circle cx="14" cy="14" r="2.2" fill="currentColor" />
      </svg>
      {!compact && (
        <span className="font-mono text-xs font-bold tracking-widest text-foreground uppercase">
          GODSEYE
        </span>
      )}
    </div>
  );
};
