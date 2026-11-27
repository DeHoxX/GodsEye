import React from "react";
import { Cpu, Menu, PanelLeftOpen, Sparkles } from "lucide-react";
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
      {!sidebarCollapsed && (
        <Sidebar
          currentRoute={currentRoute}
          onNavigate={onNavigate}
          sources={sources}
          selectedSourceId={selectedSourceId}
          onSelectSource={onSelectSource}
          width={sidebarWidth}
          onResizeWidth={onResizeSidebarWidth}
          onCollapseDesktop={onToggleSidebarCollapsed}
          mobileOpen={mobileMenuOpen}
          onCloseMobile={() => onSetMobileMenuOpen(false)}
        />
      )}

      {sidebarCollapsed && (
        <Sidebar
          currentRoute={currentRoute}
          onNavigate={onNavigate}
          sources={sources}
          selectedSourceId={selectedSourceId}
          onSelectSource={onSelectSource}
          width={0}
          onResizeWidth={onResizeSidebarWidth}
          onCollapseDesktop={onToggleSidebarCollapsed}
          mobileOpen={mobileMenuOpen}
          onCloseMobile={() => onSetMobileMenuOpen(false)}
        />
      )}

      <main className="studio-grid-bg relative min-w-0 flex-1 overflow-x-hidden">
        <div className="page-grid-bg pointer-events-none absolute inset-0 opacity-60" />

        {/* Subtle geometric studio trace corners (Arch-Nemesis signature motif in emerald) */}
        <svg
          className="pointer-events-none fixed top-0 left-0 z-0 h-56 w-56 opacity-20"
          viewBox="0 0 220 220"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M0 78H68L92 54V0"
            stroke="var(--accent-primary)"
            strokeWidth="1"
          />
          <path
            d="M0 128H92L128 92V0"
            stroke="var(--border-strong)"
            strokeWidth="1"
          />
        </svg>

        {/* Top floating controls matching Arch-Nemesis (top-left expand/mobile + top-right telemetry pill) */}
        <div className="sticky top-0 z-30 flex items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onSetMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="flex size-8 items-center justify-center rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-panel)]/95 text-[var(--text-secondary)] backdrop-blur-xs hover:border-[var(--accent-primary)] hover:text-[var(--text-primary)] md:hidden cursor-pointer"
            >
              <Menu className="size-4" />
            </button>
            {sidebarCollapsed && (
              <button
                type="button"
                onClick={onToggleSidebarCollapsed}
                title="Expand sidebar"
                aria-label="Expand sidebar"
                className="hidden size-8 items-center justify-center rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-panel)]/95 text-[var(--text-secondary)] backdrop-blur-xs hover:border-[var(--accent-primary)] hover:text-[var(--text-primary)] md:flex cursor-pointer"
              >
                <PanelLeftOpen className="size-4" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-2 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-panel)]/90 px-3 py-1 font-mono text-[11px] text-[var(--text-secondary)] backdrop-blur-xs">
            <Cpu className="size-3.5 text-[var(--accent-primary)]" />
            <span className="hidden sm:inline">
              {health
                ? `${health.device.toUpperCase()} · ${health.yolo_model}`
                : "Connecting backend..."}
            </span>
            <span className="text-[var(--border-strong)]">|</span>
            <Sparkles
              className={[
                "size-3.5",
                vlmHealthy ? "text-[var(--accent-lime)]" : "text-[var(--text-secondary)]",
              ].join(" ")}
            />
            <span className={vlmHealthy ? "text-[var(--accent-lime)]" : ""}>
              VLM: {health?.vlm_provider ?? "gemini"} ({health?.vlm_status ?? "checking"})
            </span>
          </div>
        </div>

        <div className="animate-studio-fade-up relative z-10 mx-auto max-w-7xl px-4 pb-10 sm:px-8">
          {children}
        </div>
      </main>
    </div>
  );
};
