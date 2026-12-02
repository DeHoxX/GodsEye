import React, { useMemo, useState } from "react";
import {
  Activity,
  Camera,
  PanelLeftClose,
  Search,
  Settings,
  Video,
  X,
} from "lucide-react";
import type { SourceItem } from "../../types/api";
import { BrandMark } from "../ui/BrandMark";

export type NavRoute = "/" | "/sources" | "/events" | "/settings";

export const NAV_ITEMS: Array<{
  route: NavRoute;
  label: string;
  icon: React.FC<{ className?: string }>;
}> = [
  { route: "/", label: "Live Monitor", icon: Activity },
  { route: "/events", label: "Events", icon: Search },
  { route: "/sources", label: "Sources", icon: Camera },
  { route: "/settings", label: "Settings", icon: Settings },
];

interface SidebarProps {
  currentRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  sources: SourceItem[];
  selectedSourceId: string | null;
  onSelectSource: (sourceId: string) => void;
  width: number;
  isCollapsed: boolean;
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
  isCollapsed,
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

  const handleNavClick = (route: NavRoute, isMobile: boolean) => {
    onNavigate(route);
    if (isMobile) onCloseMobile();
  };

  const renderContent = (isMobile: boolean) => (
    <div className="flex h-full flex-col bg-sidebar-bg p-3 text-foreground select-none">
      {/* Top Row: BrandMark + Collapse toggle (Arch-Nemesis Sidebar header) */}
      <div className="mb-3 flex items-center justify-between border-b border-border/40 pb-3">
        <button
          type="button"
          onClick={() => handleNavClick("/", isMobile)}
          className="cursor-pointer text-left flex items-center"
        >
          <BrandMark />
        </button>
        <button
          type="button"
          onClick={isMobile ? onCloseMobile : onCollapseDesktop}
          aria-label={isMobile ? "Close sidebar" : "Collapse sidebar"}
          title={isMobile ? "Close navigation" : "Collapse sidebar"}
          className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-card/60 hover:text-foreground cursor-pointer"
        >
          {isMobile ? <X className="size-4" /> : <PanelLeftClose className="size-4" />}
        </button>
      </div>

      {/* Primary Action + Secondary 2-Col Grid matching Arch-Nemesis */}
      <nav aria-label="Main navigation" className="space-y-1.5">
        <button
          type="button"
          onClick={() => handleNavClick("/", isMobile)}
          className={[
            "flex h-8 w-full items-center gap-2 rounded-lg border px-2.5 font-mono text-xs transition-colors cursor-pointer",
            currentRoute === "/"
              ? "border-brand-accent/60 bg-card/80 text-foreground"
              : "border-border/60 bg-card/40 text-foreground hover:bg-card/80",
          ].join(" ")}
        >
          <Activity className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="truncate">Live Monitor</span>
        </button>

        <div className="grid grid-cols-2 gap-1.5">
          {NAV_ITEMS.filter((i) => i.route !== "/" && i.route !== "/settings").map(
            ({ route, label, icon: Icon }) => {
              const active = currentRoute === route;
              return (
                <button
                  key={route}
                  type="button"
                  onClick={() => handleNavClick(route, isMobile)}
                  className={[
                    "flex h-8 items-center gap-1.5 rounded-lg border px-2 font-mono text-xs transition-colors cursor-pointer",
                    active
                      ? "border-brand-accent/60 bg-card/80 text-foreground"
                      : "border-border/60 bg-card/40 text-foreground hover:bg-card/80",
                  ].join(" ")}
                >
                  <Icon className="size-3.5 shrink-0 text-muted-foreground" />
                  <span className="truncate">{label}</span>
                </button>
              );
            },
          )}
        </div>

        <button
          type="button"
          onClick={() => handleNavClick("/settings", isMobile)}
          className={[
            "flex h-8 w-full items-center gap-2 rounded-lg border px-2.5 font-mono text-xs transition-colors cursor-pointer",
            currentRoute === "/settings"
              ? "border-brand-accent/60 bg-card/80 text-foreground"
              : "border-border/60 bg-card/40 text-foreground hover:bg-card/80",
          ].join(" ")}
        >
          <Settings className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="truncate">Settings</span>
        </button>
      </nav>

      {/* Hairline Divider */}
      <div className="my-3 h-px w-full bg-border/40" />

      {/* Workspace Sources (removed in Step 3) */}
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="mb-2 flex items-center justify-between px-1">
          <span className="font-mono text-[10px] tracking-wider text-muted-foreground uppercase">
            YOUR WORKSPACE
          </span>
          <span className="font-mono text-[10px] text-muted-foreground">
            {sources.filter((s) => s.state === "connected").length}/{sources.length}
          </span>
        </div>

        <div className="relative mb-3">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <input
            type="text"
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder="Search sources..."
            className="w-full rounded-md border border-border/60 bg-card/40 py-1.5 pr-2 pl-8 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:border-brand-accent/60 focus:outline-none focus:ring-1 focus:ring-brand-accent/60"
          />
        </div>

        <div className="sidebar-scrollbar min-h-0 flex-1 space-y-0.5 overflow-y-auto pr-0.5">
          {filteredSources.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border/40 px-3 py-4 text-center font-mono text-[11px] text-muted-foreground">
              No sources configured yet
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
                    "flex h-8 w-full items-center justify-between rounded-lg px-2.5 text-left transition-colors cursor-pointer",
                    isSelected
                      ? "bg-muted text-foreground"
                      : "text-foreground/85 hover:bg-muted/50 hover:text-foreground",
                  ].join(" ")}
                >
                  <div className="flex min-w-0 items-center gap-2 pr-2">
                    <Video className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate font-mono text-xs">{src.name}</span>
                  </div>
                  <span
                    className={[
                      "inline-flex shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 font-mono text-[9px] uppercase",
                      isLive
                        ? "border border-[var(--status-success-border)] bg-[var(--status-success-bg)] text-[var(--status-success)] font-semibold"
                        : "text-muted-foreground",
                    ].join(" ")}
                  >
                    <span
                      className={[
                        "size-1.5 rounded-full",
                        isLive ? "bg-[var(--status-success)]" : "bg-muted-foreground/60",
                      ].join(" ")}
                    />
                    {isLive ? "LIVE" : src.state}
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );

  return (
    <>
      {!isCollapsed && (
        <aside
          id="app-sidebar"
          aria-label="Navigation and sources"
          style={{ width }}
          className="sticky top-0 hidden h-screen shrink-0 border-r border-border/40 bg-sidebar-bg md:block"
        >
          <div className="h-full bg-sidebar-bg">{renderContent(false)}</div>
          <div
            onMouseDown={handleDragStart}
            title="Drag to resize sidebar"
            aria-label="Resize sidebar"
            className="absolute top-0 right-0 h-full w-2 cursor-col-resize hover:bg-muted-foreground/30"
          />
        </aside>
      )}

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-black/40 dark:bg-black/60"
            onClick={onCloseMobile}
          />
          <aside className="relative z-10 h-full w-72 max-w-[85vw] border-r border-border/60 bg-sidebar-bg shadow-2xl">
            {renderContent(true)}
          </aside>
        </div>
      )}
    </>
  );
};
