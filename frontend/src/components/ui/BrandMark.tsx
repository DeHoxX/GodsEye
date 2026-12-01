import React from "react";

interface BrandMarkProps {
  compact?: boolean;
}

/** Minimal geometric hexagon-eye mark matching Arch-Nemesis BrandMark geometry in green. */
export const BrandMark: React.FC<BrandMarkProps> = ({ compact = false }) => {
  return (
    <div className="flex items-center gap-2.5 select-none">
      <svg
        width="24"
        height="24"
        viewBox="0 0 28 28"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="shrink-0"
        aria-hidden="true"
      >
        <path
          d="M14 2L24.5 8V20L14 26L3.5 20V8L14 2Z"
          stroke="var(--accent-primary)"
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
        <path
          d="M7.5 14C9.5 10.6 11.7 9 14 9C16.3 9 18.5 10.6 20.5 14C18.5 17.4 16.3 19 14 19C11.7 19 9.5 17.4 7.5 14Z"
          stroke="var(--text-secondary)"
          strokeWidth="1.3"
          strokeLinejoin="round"
        />
        <circle cx="14" cy="14" r="2.2" fill="var(--accent-primary)" />
      </svg>
      {!compact && (
        <span className="font-mono text-xs font-semibold tracking-wider text-[var(--text-primary)] uppercase">
          GODSEYE
        </span>
      )}
    </div>
  );
};
