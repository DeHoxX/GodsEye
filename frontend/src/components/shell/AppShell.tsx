import React from "react";
import { Cpu, Menu, PanelLeft, Sparkles } from "lucide-react";
import type { HealthInfo, SourceItem } from "../../types/api";
import { NavRoute, Sidebar } from "./Sidebar";

interface AppShellProps {
  currentRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  sources: SourceItem[];
  selectedSourceId: string | null;
  onSelectSource: (sourceId: string) => void;
  health: HealthInfo | null;
  sidebarCollapsed: boolean;
  onToggleSidebarCollapsed: () => void;
  sidebarWidth: number;
  onResizeSidebarWidth: (w: number) => void;
  mobileMenuOpen: boolean;
  onSetMobileMenuOpen: (open: boolean) => void;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({
  currentRoute,
  onNavigate,
  sources,
  selectedSourceId,
  onSelectSource,
  health,
  sidebarCollapsed,
  onToggleSidebarCollapsed,
  sidebarWidth,
  onResizeSidebarWidth,
  mobileMenuOpen,
  onSetMobileMenuOpen,
  children,
}) => {
  const vlmHealthy = health?.vlm_status === "healthy";

  return (
    <div className="flex min-h-screen w-full bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <Sidebar
        currentRoute={currentRoute}
        onNavigate={onNavigate}
        sources={sources}
        selectedSourceId={selectedSourceId}
        onSelectSource={onSelectSource}
        width={sidebarWidth}
        isCollapsed={sidebarCollapsed}
        onResizeWidth={onResizeSidebarWidth}
        onCollapseDesktop={onToggleSidebarCollapsed}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => onSetMobileMenuOpen(false)}
      />

      {/* Fixed top-left sidebar toggle matching Arch-Nemesis fixed top-3 left-3 */}
      {sidebarCollapsed && (
        <button
          type="button"
          onClick={onToggleSidebarCollapsed}
          title="Open navigation sidebar"
          aria-label="Toggle navigation sidebar"
          className="fixed top-3 left-3 z-40 hidden size-8 items-center justify-center rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-panel)]/95 text-[var(--text-secondary)] backdrop-blur-sm transition-colors hover:border-[var(--accent-primary)]/60 hover:text-[var(--text-primary)] md:flex cursor-pointer"
        >
          <PanelLeft className="size-4" />
        </button>
      )}

      <button
        type="button"
        onClick={() => onSetMobileMenuOpen(true)}
        title="Open navigation menu"
        aria-label="Toggle mobile navigation menu"
        className="fixed top-3 left-3 z-40 flex size-8 items-center justify-center rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-panel)]/95 text-[var(--text-secondary)] backdrop-blur-sm transition-colors hover:border-[var(--accent-primary)]/60 hover:text-[var(--text-primary)] md:hidden cursor-pointer"
      >
        <Menu className="size-4" />
      </button>

      {/* Fixed top-right compact runtime status pill matching Arch-Nemesis top-3 right-3 */}
      <div className="fixed top-3 right-3 z-40 flex h-8 items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-panel)]/95 px-2.5 font-mono text-[11px] text-[var(--text-secondary)] backdrop-blur-sm">
        <Cpu className="size-3.5 text-[var(--accent-primary)]" />
        <span className="hidden sm:inline">
          {health ? `${health.device.toUpperCase()} · ${health.yolo_model}` : "Connecting..."}
        </span>
        <span className="text-[var(--text-secondary)]/75" aria-hidden="true">|</span>
        <Sparkles
          className={[
            "size-3.5",
            vlmHealthy ? "text-[var(--accent-bright)]" : "text-[var(--text-secondary)]",
          ].join(" ")}
        />
        <span className={vlmHealthy ? "text-[var(--accent-bright)]" : ""}>
          VLM: {health?.vlm_provider ?? "gemini"} ({health?.vlm_status ?? "checking"})
        </span>
      </div>

      <main className="studio-grid-bg relative min-w-0 flex-1 overflow-x-hidden">
        <div className="page-grid-bg pointer-events-none absolute inset-0 opacity-60" />

        {/* Architectural corner circuit traces (Arch-Nemesis signature motif in emerald) */}
        <svg
          className="pointer-events-none fixed top-0 left-0 z-0 h-56 w-56 opacity-20"
          viewBox="0 0 220 220"
          fill="none"
          aria-hidden="true"
        >
          <path d="M0 78H68L92 54V0" stroke="var(--accent-primary)" strokeWidth="1" />
          <path d="M0 128H92L128 92V0" stroke="var(--border-strong)" strokeWidth="1" />
        </svg>

        <svg
          className="pointer-events-none fixed right-0 bottom-0 z-0 h-56 w-56 opacity-20"
          viewBox="0 0 220 220"
          fill="none"
          aria-hidden="true"
        >
          <path d="M220 142H152L128 166V220" stroke="var(--accent-primary)" strokeWidth="1" />
          <path d="M220 92H128L92 128V220" stroke="var(--border-strong)" strokeWidth="1" />
        </svg>

        <div className="animate-studio-fade-up relative z-10 min-h-screen">{children}</div>
      </main>
    </div>
  );
};
