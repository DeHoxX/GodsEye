import React, { useMemo, useState } from "react";
import {
  Activity,
  Bell,
  Boxes,
  Camera,
  PanelLeftClose,
  Search,
  Settings,
  Video,
  X,
} from "lucide-react";
import type { SourceItem } from "../../types/api";
import { BrandMark } from "../ui/BrandMark";

export type NavRoute =
  | "/"
  | "/sources"
  | "/modules"
  | "/events"
  | "/triggers"
  | "/settings";

export const NAV_ITEMS: Array<{
  route: NavRoute;
  label: string;
  icon: React.FC<{ className?: string }>;
}> = [
  { route: "/", label: "Live Monitor", icon: Activity },
  { route: "/sources", label: "Sources", icon: Camera },
  { route: "/modules", label: "Modules", icon: Boxes },
  { route: "/events", label: "Events & Search", icon: Search },
  { route: "/triggers", label: "Triggers", icon: Bell },
  { route: "/settings", label: "Settings", icon: Settings },
];

interface SidebarProps {
  currentRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  sources: SourceItem[];
  selectedSourceId: string | null;
  onSelectSource: (sourceId: string) => void;
  width: number;
  onResizeWidth: (width: number) => void;
  onCollapseDesktop: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  currentRoute,
  onNavigate,
  sources,
  selectedSourceId,
  onSelectSource,
  width,
  onResizeWidth,
  onCollapseDesktop,
  mobileOpen,
  onCloseMobile,
}) => {
  const [filterText, setFilterText] = useState("");

  const filteredSources = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    if (!q) return sources;
    return sources.filter(
      (s) => s.name.toLowerCase().includes(q) || s.kind.toLowerCase().includes(q),
    );
  }, [sources, filterText]);

  const handleDragStart = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = width;
    const onMove = (moveEvt: MouseEvent) => {
      const next = Math.max(240, Math.min(420, startWidth + (moveEvt.clientX - startX)));
      onResizeWidth(next);
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const renderContent = (isMobile: boolean) => (
    <div className="flex h-full flex-col bg-[var(--bg-panel)] p-3 text-[var(--text-primary)]">
      {/* Header */}
      <div className="mb-3 flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
        <button
          type="button"
          onClick={() => {
            onNavigate("/");
            if (isMobile) onCloseMobile();
          }}
          className="cursor-pointer text-left"
        >
          <BrandMark />
        </button>
        <button
          type="button"
          onClick={isMobile ? onCloseMobile : onCollapseDesktop}
          title={isMobile ? "Close navigation" : "Collapse sidebar"}
          className="flex size-7 items-center justify-center rounded-lg border border-transparent text-[var(--text-secondary)] hover:border-[var(--border-subtle)] hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          {isMobile ? <X className="size-4" /> : <PanelLeftClose className="size-4" />}
        </button>
      </div>

      {/* Primary Navigation */}
      <nav aria-label="Main navigation" className="space-y-1">
        {NAV_ITEMS.map(({ route, label, icon: Icon }) => {
          const active = currentRoute === route;
          return (
            <button
              key={route}
              type="button"
              onClick={() => {
                onNavigate(route);
                if (isMobile) onCloseMobile();
              }}
              className={[
                "flex h-8 w-full items-center gap-2.5 rounded-lg px-2.5 font-mono text-xs transition-colors cursor-pointer",
                active
                  ? "border border-[var(--accent-primary)] bg-[var(--bg-surface)] font-medium text-[var(--accent-lime)]"
                  : "border border-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)]",
              ].join(" ")}
            >
              <Icon className="size-3.5 shrink-0" />
              <span className="truncate">{label}</span>
            </button>
          );
        })}
      </nav>

      {/* Workspace Sources */}
      <div className="mt-5 flex min-h-0 flex-1 flex-col">
        <div className="mb-2 flex items-center justify-between px-1">
          <span className="font-mono text-[10px] font-semibold tracking-wider text-[var(--text-secondary)] uppercase">
            Active Sources
          </span>
          <span className="font-mono text-[10px] text-[var(--accent-lime)]">
            {sources.filter((s) => s.state === "connected").length}/{sources.length}
          </span>
        </div>

        <div className="relative mb-2">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3 -translate-y-1/2 text-[var(--text-secondary)]" />
          <input
            type="text"
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder="Filter feeds..."
            className="h-7 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pr-2 pl-7 font-mono text-[11px] text-[var(--text-primary)] placeholder:text-[var(--text-secondary)]/70 focus:border-[var(--accent-lime)] focus:outline-none"
          />
        </div>

        <div className="sidebar-scrollbar min-h-0 flex-1 space-y-1 overflow-y-auto pr-0.5">
          {filteredSources.length === 0 ? (
            <div className="rounded-lg border border-dashed border-[var(--border-subtle)] px-3 py-4 text-center font-mono text-[11px] text-[var(--text-secondary)]">
              No video sources match
            </div>
          ) : (
            filteredSources.map((src) => {
              const isSelected = selectedSourceId === src.id;
              const isLive = src.state === "connected";
              return (
                <button
                  key={src.id}
                  type="button"
                  onClick={() => {
                    onSelectSource(src.id);
                    onNavigate("/");
                    if (isMobile) onCloseMobile();
                  }}
                  className={[
                    "flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left transition-colors cursor-pointer",
                    isSelected
                      ? "border-[var(--accent-primary)] bg-[var(--bg-elevated)]"
                      : "border-transparent bg-[var(--bg-canvas)]/50 hover:border-[var(--border-subtle)] hover:bg-[var(--bg-surface)]",
                  ].join(" ")}
                >
                  <div className="min-w-0 pr-2">
                    <div className="flex items-center gap-1.5">
                      <Video className="size-3 shrink-0 text-[var(--accent-primary)]" />
                      <span className="truncate text-xs font-medium text-[var(--text-primary)]">
                        {src.name}
                      </span>
                    </div>
                    <div className="mt-0.5 font-mono text-[10px] text-[var(--text-secondary)]">
                      {src.kind.toUpperCase()} · {src.capture_fps.toFixed(1)} fps
                    </div>
                  </div>
                  <span
                    className={[
                      "inline-flex shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 font-mono text-[9px] uppercase",
                      isLive
                        ? "bg-[var(--accent-primary)] text-[var(--text-on-accent)] font-semibold"
                        : "border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)]",
                    ].join(" ")}
                  >
                    <span
                      className={[
                        "size-1.5 rounded-full",
                        isLive ? "bg-[var(--text-on-accent)]" : "bg-[var(--text-secondary)]",
                      ].join(" ")}
                    />
                    {src.state}
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* Footer note */}
      <div className="mt-3 border-t border-[var(--border-subtle)] pt-2.5 font-mono text-[10px] text-[var(--text-secondary)]">
        Session ByteTrack IDs · Privacy Safe
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop Sidebar */}
      <aside
        style={{ width }}
        className="relative hidden shrink-0 border-r border-[var(--border-subtle)] md:block"
      >
        <div className="sticky top-0 h-screen">{renderContent(false)}</div>
        <div
          onMouseDown={handleDragStart}
          title="Drag to resize sidebar"
          className="absolute top-0 right-0 h-full w-1.5 cursor-col-resize hover:bg-[var(--accent-primary)]/40"
        />
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-[var(--bg-canvas)]/80 backdrop-blur-xs"
            onClick={onCloseMobile}
          />
          <aside className="relative z-10 h-full w-72 max-w-[85vw] border-r border-[var(--border-strong)] shadow-2xl">
            {renderContent(true)}
          </aside>
        </div>
      )}
    </>
  );
};
