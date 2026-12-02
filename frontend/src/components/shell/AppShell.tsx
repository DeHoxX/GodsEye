import React from "react";
import { Menu, PanelLeft } from "lucide-react";
import type { HealthInfo, SourceItem } from "../../types/api";
import { ThemeToggle } from "../ui/ThemeToggle";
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
  const vlmUnhealthy = health?.vlm_status === "unhealthy";

  return (
    <div className="relative flex min-h-screen w-full bg-page-bg text-foreground">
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
          className="fixed top-3 left-3 z-40 hidden size-8 items-center justify-center rounded-lg border border-border/60 bg-sidebar-bg text-muted-foreground shadow-md transition-colors hover:bg-card hover:text-foreground md:flex cursor-pointer"
        >
          <PanelLeft className="size-4" />
        </button>
      )}

      <button
        type="button"
        onClick={() => onSetMobileMenuOpen(true)}
        title="Open navigation menu"
        aria-label="Toggle mobile navigation menu"
        className="fixed top-3 left-3 z-40 flex size-8 items-center justify-center rounded-lg border border-border/60 bg-sidebar-bg text-muted-foreground shadow-md transition-colors hover:bg-card hover:text-foreground md:hidden cursor-pointer"
      >
        <Menu className="size-4" />
      </button>

      <main className="studio-grid-bg relative isolate min-w-0 flex-1 overflow-x-hidden">
        <div className="page-grid-bg pointer-events-none absolute inset-0 opacity-60" />

        {/* Architectural corner circuit traces matching Arch-Nemesis StudioCornerCircuits */}
        <div
          aria-hidden="true"
          data-studio-bg="true"
          className="pointer-events-none absolute inset-0 z-0 overflow-hidden select-none"
        >
          <svg
            className="absolute top-0 left-0 text-line-strong dark:text-white/[0.14]"
            width="340"
            height="260"
            viewBox="0 0 340 260"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path
              d="M 210 0 L 210 50 Q 210 65 199 76 L 121 154 Q 110 165 95 165 L 0 165"
              stroke="currentColor"
              strokeWidth="1"
            />
            <path
              d="M 105 0 L 105 70 Q 105 85 90 85 L 0 85"
              stroke="currentColor"
              strokeWidth="1"
            />
            <path
              d="M 300 0 L 300 20 Q 300 35 289 46 L 249 86 Q 238 97 223 97 L 170 97"
              stroke="currentColor"
              strokeWidth="1"
            />
          </svg>

          <svg
            className="absolute right-0 bottom-0 text-line-strong dark:text-white/[0.14]"
            width="340"
            height="260"
            viewBox="0 0 340 260"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path
              d="M 340 60 L 295 105 Q 284 116 284 131 L 284 185 Q 284 200 269 200 L 80 200"
              stroke="currentColor"
              strokeWidth="1"
            />
            <path
              d="M 340 120 L 315 145 Q 304 156 304 171 L 304 235 Q 304 250 289 250 L 170 250"
              stroke="currentColor"
              strokeWidth="1"
            />
            <path d="M 250 200 L 210 200" stroke="currentColor" strokeWidth="1" />
          </svg>
        </div>

        <div className="animate-studio-fade-up relative z-10 flex min-h-screen flex-col">
          <header className="flex h-11 shrink-0 items-center justify-end gap-2 px-6">
            <div
              data-testid="runtime-status-indicator"
              title={
                health
                  ? `${health.device.toUpperCase()} · ${health.yolo_model} | VLM: ${health.vlm_provider ?? "gemini"} (${health.vlm_status ?? "checking"})`
                  : "Connecting to backend..."
              }
              className="inline-flex h-8 items-center gap-2 rounded-lg border border-line bg-surface px-2.5 text-xs text-muted-foreground"
            >
              <span
                aria-hidden="true"
                className={[
                  "size-2 rounded-full",
                  vlmUnhealthy
                    ? "bg-destructive"
                    : vlmHealthy
                      ? "bg-[var(--status-success)]"
                      : "bg-muted-foreground",
                ].join(" ")}
              />
              <span
                className={
                  vlmUnhealthy
                    ? "text-destructive"
                    : vlmHealthy
                      ? "text-foreground"
                      : "text-muted-foreground"
                }
              >
                {vlmUnhealthy ? "AI offline" : health ? "Ready" : "Connecting"}
              </span>
            </div>
            <ThemeToggle />
          </header>
          <div className="flex flex-1 flex-col">{children}</div>
        </div>
      </main>
    </div>
  );
};
