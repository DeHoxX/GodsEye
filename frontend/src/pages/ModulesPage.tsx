import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Boxes,
  CheckCircle2,
  MousePointerClick,
  RefreshCw,
  RotateCcw,
  Save,
  Trash2,
} from "lucide-react";
import {
  buildSnapshotUrl,
  fetchModules,
  updateSourceModule,
} from "../api/client";
import type { ModuleDescriptor, SourceItem } from "../types/api";
import {
  Badge,
  Button,
  Card,
  EmptyStateCard,
  ErrorBanner,
  SectionEyebrow,
} from "../components/ui/Primitives";

interface ModulesPageProps {
  sources: SourceItem[];
  selectedSourceId?: string | null;
  onSelectSource?: (sourceId: string) => void;
  onNavigate?: (route: string) => void;
}

interface LocalModuleDraft {
  enabled: boolean;
  config: Record<string, unknown>;
  polygonJson: string;
}

const DEFAULT_POLYGON: Array<[number, number]> = [
  [0.2, 0.2],
  [0.8, 0.2],
  [0.8, 0.8],
  [0.2, 0.8],
];

function parsePolygon(raw: unknown): Array<[number, number]> {
  if (!Array.isArray(raw)) return DEFAULT_POLYGON;
  const pts: Array<[number, number]> = [];
  for (const pt of raw) {
    if (Array.isArray(pt) && pt.length === 2) {
      const x = Number(pt[0]);
      const y = Number(pt[1]);
      if (!Number.isNaN(x) && !Number.isNaN(y) && x >= 0 && x <= 1 && y >= 0 && y <= 1) {
        pts.push([Number(x.toFixed(4)), Number(y.toFixed(4))]);
      }
    }
  }
  return pts.length >= 3 ? pts : DEFAULT_POLYGON;
}

export const ModulesPage: React.FC<ModulesPageProps> = ({
  sources,
  selectedSourceId: propSourceId,
  onSelectSource,
  onNavigate,
}) => {
  const [modules, setModules] = useState<ModuleDescriptor[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState<string>(() => {
    try {
      const q = new URLSearchParams(window.location.search).get("source");
      if (q && q.trim()) return q.trim();
    } catch {
      // ignore invalid URL search
    }
    return propSourceId || sources[0]?.id || "";
  });
  const [drafts, setDrafts] = useState<Record<string, LocalModuleDraft>>({});
  const [snapshotUrl, setSnapshotUrl] = useState<string>("");
  const [snapshotBroken, setSnapshotBroken] = useState<boolean>(false);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [savedBanner, setSavedBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const stageRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (propSourceId && sources.some((s) => s.id === propSourceId)) {
      setSelectedSourceId(propSourceId);
      return;
    }
    if (!selectedSourceId && sources.length > 0) {
      setSelectedSourceId(sources[0].id);
    } else if (selectedSourceId && sources.length > 0 && !sources.some((s) => s.id === selectedSourceId)) {
      setSelectedSourceId(sources[0].id);
    }
  }, [sources, selectedSourceId, propSourceId]);

  const loadModules = async () => {
    try {
      const list = await fetchModules();
      setModules(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load detection modules");
    }
  };

  useEffect(() => {
    void loadModules();
  }, []);

  useEffect(() => {
    if (!selectedSourceId) return;
    setSnapshotBroken(false);
    setSnapshotUrl(buildSnapshotUrl(selectedSourceId));
  }, [selectedSourceId]);

  // Synchronize draft controls whenever modules or selectedSourceId change
  useEffect(() => {
    if (!selectedSourceId || modules.length === 0) return;
    const nextDrafts: Record<string, LocalModuleDraft> = {};
    for (const mod of modules) {
      const existing = mod.source_configs.find((sc) => sc.source_id === selectedSourceId);
      const cfg = existing ? { ...mod.default_config, ...existing.config } : { ...mod.default_config };
      const poly = mod.module_id === "zone_intrusion" ? parsePolygon(cfg.polygon) : DEFAULT_POLYGON;
      nextDrafts[mod.module_id] = {
        enabled: existing ? existing.enabled : false,
        config: cfg,
        polygonJson: JSON.stringify(poly),
      };
    }
    setDrafts(nextDrafts);
  }, [modules, selectedSourceId]);

  const activeSource = useMemo(
    () => sources.find((s) => s.id === selectedSourceId) ?? null,
    [sources, selectedSourceId],
  );

  const updateDraftConfig = (moduleId: string, patch: Record<string, unknown>) => {
    setDrafts((prev) => {
      const current = prev[moduleId];
      if (!current) return prev;
      return {
        ...prev,
        [moduleId]: {
          ...current,
          config: { ...current.config, ...patch },
        },
      };
    });
  };

  const toggleDraftEnabled = (moduleId: string) => {
    setDrafts((prev) => {
      const current = prev[moduleId];
      if (!current) return prev;
      return {
        ...prev,
        [moduleId]: {
          ...current,
          enabled: !current.enabled,
        },
      };
    });
  };

  const handleCanvasClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const stage = stageRef.current;
    const zoneDraft = drafts["zone_intrusion"];
    if (!stage || !zoneDraft) return;
    const rect = stage.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;

    const nx = Math.max(0, Math.min(1, Number(((e.clientX - rect.left) / rect.width).toFixed(4))));
    const ny = Math.max(0, Math.min(1, Number(((e.clientY - rect.top) / rect.height).toFixed(4))));

    const currentPts = Array.isArray(zoneDraft.config.polygon)
      ? (zoneDraft.config.polygon as Array<[number, number]>)
      : [];
    const nextPts: Array<[number, number]> = [...currentPts, [nx, ny]];
    setDrafts((prev) => ({
      ...prev,
      zone_intrusion: {
        ...prev.zone_intrusion,
        config: { ...prev.zone_intrusion.config, polygon: nextPts },
        polygonJson: JSON.stringify(nextPts),
      },
    }));
  };

  const setPolygonPoints = (pts: Array<[number, number]>) => {
    setDrafts((prev) => {
      const cur = prev["zone_intrusion"];
      if (!cur) return prev;
      return {
        ...prev,
        zone_intrusion: {
          ...cur,
          config: { ...cur.config, polygon: pts },
          polygonJson: JSON.stringify(pts),
        },
      };
    });
  };

  const handleSaveModule = async (moduleId: string) => {
    if (!selectedSourceId) return;
    const draft = drafts[moduleId];
    if (!draft) return;

    setSavingId(moduleId);
    setError(null);
    setSavedBanner(null);
    try {
      const payloadConfig = { ...draft.config };
      if (moduleId === "zone_intrusion") {
        const parsed = JSON.parse(draft.polygonJson) as unknown;
        if (!Array.isArray(parsed) || parsed.length < 3) {
          throw new Error("Zone polygon JSON must have at least 3 [x, y] points.");
        }
        payloadConfig.polygon = parsed;
      }

      await updateSourceModule(selectedSourceId, moduleId, {
        enabled: draft.enabled,
        config: payloadConfig,
      });
      await loadModules();
      setSavedBanner(`Saved ${moduleId} configuration for ${activeSource?.name ?? selectedSourceId}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to save ${moduleId}`);
    } finally {
      setSavingId(null);
    }
  };

  const zoneDraft = drafts["zone_intrusion"];
  const zonePoints: Array<[number, number]> = useMemo(() => {
    if (!zoneDraft) return DEFAULT_POLYGON;
    const raw = zoneDraft.config.polygon;
    if (!Array.isArray(raw)) return [];
    return raw.filter(
      (pt): pt is [number, number] =>
        Array.isArray(pt) && pt.length === 2 && typeof pt[0] === "number" && typeof pt[1] === "number",
    );
  }, [zoneDraft]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border pb-5">
        <div>
          <SectionEyebrow>Per-Source Analytics Plugins · Real-Time Execution</SectionEyebrow>
          <div className="mt-2 flex items-center gap-3">
            {onNavigate && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => onNavigate("/sources")}
              >
                <ArrowLeft className="size-3.5" /> Sources
              </Button>
            )}
            <h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
              Detection Modules
            </h1>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            Enable and tune analytics adapters independently per source. Enabled modules inspect every detected frame and emit thumbnail-backed events.
          </p>
        </div>

        {sources.length > 0 && (
          <div className="flex items-center gap-2">
            <label
              htmlFor="module-source-select"
              className="font-mono text-[11px] text-muted-foreground uppercase"
            >
              Target Source
            </label>
            <select
              id="module-source-select"
              value={selectedSourceId}
              onChange={(e) => {
                const nextId = e.target.value;
                setSelectedSourceId(nextId);
                onSelectSource?.(nextId);
                window.history.replaceState({}, "", `/modules?source=${encodeURIComponent(nextId)}`);
              }}
              className="h-9 rounded-lg border border-border bg-card px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
            >
              {sources.map((src) => (
                <option key={src.id} value={src.id}>
                  {src.name} ({src.state})
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {savedBanner && (
        <div className="flex items-center gap-2 rounded-xl border border-brand-accent bg-card px-4 py-2.5 font-mono text-xs text-foreground">
          <CheckCircle2 className="size-4" />
          {savedBanner}
        </div>
      )}

      {sources.length === 0 ? (
        <EmptyStateCard
          icon={<Boxes className="size-5" />}
          title="No video sources configured"
          description="Create at least one video source on the Sources page before enabling per-camera detection modules or drawing zone intrusion polygons."
        />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {modules.map((mod) => {
              const draft = drafts[mod.module_id];
              if (!draft) return null;
              const isZone = mod.module_id === "zone_intrusion";

              return (
                <Card
                  key={mod.module_id}
                  className={["p-5 space-y-4", isZone ? "lg:col-span-2" : ""].join(" ")}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-base font-semibold text-foreground">
                          {mod.name}
                        </h2>
                        <Badge tone={draft.enabled ? "success" : "surface"}>
                          {draft.enabled ? "ENABLED" : "DISABLED"}
                        </Badge>
                        {mod.event_types.map((evt) => (
                          <Badge key={evt} tone="outline">
                            {evt}
                          </Badge>
                        ))}
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                        {mod.description}
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant={draft.enabled ? "outline" : "secondary"}
                        onClick={() => toggleDraftEnabled(mod.module_id)}
                      >
                        {draft.enabled ? "Disable" : "Enable"}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        disabled={savingId === mod.module_id}
                        onClick={() => void handleSaveModule(mod.module_id)}
                      >
                        <Save className="size-3.5" />
                        {savingId === mod.module_id ? "Saving..." : "Save Module"}
                      </Button>
                    </div>
                  </div>

                  {/* Parameter fields */}
                  {mod.module_id === "person_counter" && (
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div>
                        <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                          Target Class
                        </label>
                        <input
                          type="text"
                          value={String(draft.config.target_class ?? "person")}
                          onChange={(e) =>
                            updateDraftConfig(mod.module_id, { target_class: e.target.value })
                          }
                          className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                          Alert Threshold (&ge;)
                        </label>
                        <input
                          type="number"
                          min={1}
                          max={100}
                          value={Number(draft.config.alert_threshold ?? 2)}
                          onChange={(e) =>
                            updateDraftConfig(mod.module_id, {
                              alert_threshold: Number(e.target.value),
                            })
                          }
                          className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                          Cooldown (sec)
                        </label>
                        <input
                          type="number"
                          min={0.5}
                          max={300}
                          step="0.5"
                          value={Number(draft.config.cooldown_sec ?? 5)}
                          onChange={(e) =>
                            updateDraftConfig(mod.module_id, {
                              cooldown_sec: Number(e.target.value),
                            })
                          }
                          className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                        />
                      </div>
                    </div>
                  )}

                  {mod.module_id === "loitering" && (
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div>
                        <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                          Target Class (* = any)
                        </label>
                        <input
                          type="text"
                          value={String(draft.config.target_class ?? "person")}
                          onChange={(e) =>
                            updateDraftConfig(mod.module_id, { target_class: e.target.value })
                          }
                          className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                          Dwell Threshold (sec)
                        </label>
                        <input
                          type="number"
                          min={1}
                          max={600}
                          step="0.5"
                          value={Number(draft.config.threshold_seconds ?? 5)}
                          onChange={(e) =>
                            updateDraftConfig(mod.module_id, {
                              threshold_seconds: Number(e.target.value),
                            })
                          }
                          className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                          Min Confidence
                        </label>
                        <input
                          type="number"
                          min={0.05}
                          max={0.99}
                          step="0.05"
                          value={Number(draft.config.min_confidence ?? 0.35)}
                          onChange={(e) =>
                            updateDraftConfig(mod.module_id, {
                              min_confidence: Number(e.target.value),
                            })
                          }
                          className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                        />
                      </div>
                    </div>
                  )}

                  {isZone && (
                    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
                      {/* Interactive Normalized ROI Polygon Canvas */}
                      <div className="space-y-2.5 lg:col-span-7">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-rust dark:text-brand-accent uppercase">
                            <MousePointerClick className="size-3.5" />
                            Click inside frame to add ROI vertices (0..1 normalized)
                          </span>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => {
                                setSnapshotBroken(false);
                                setSnapshotUrl(buildSnapshotUrl(selectedSourceId));
                              }}
                            >
                              <RefreshCw className="size-3" /> Refresh Snapshot
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => setPolygonPoints(zonePoints.slice(0, -1))}
                            >
                              <RotateCcw className="size-3" /> Undo Point
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => setPolygonPoints(DEFAULT_POLYGON)}
                            >
                              Default Box
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              onClick={() => setPolygonPoints([])}
                            >
                              <Trash2 className="size-3" /> Clear
                            </Button>
                          </div>
                        </div>

                        <div
                          ref={stageRef}
                          onClick={handleCanvasClick}
                          className="relative aspect-video w-full cursor-crosshair overflow-hidden rounded-lg border border-line-strong bg-page-bg select-none"
                        >
                          {snapshotUrl && !snapshotBroken ? (
                            <img
                              src={snapshotUrl}
                              alt="Source ROI frame"
                              onError={() => setSnapshotBroken(true)}
                              className="h-full w-full object-fill opacity-85"
                              draggable={false}
                            />
                          ) : (
                            <div className="page-grid-bg flex h-full w-full flex-col items-center justify-center p-4 text-center">
                              <p className="font-mono text-xs text-muted-foreground">
                                Live snapshot unavailable (start source or draw directly on normalized 0..1 grid)
                              </p>
                            </div>
                          )}

                          <svg
                            viewBox="0 0 1000 1000"
                            preserveAspectRatio="none"
                            className="pointer-events-none absolute inset-0 h-full w-full"
                          >
                            {zonePoints.length >= 2 && (
                              <polygon
                                points={zonePoints
                                  .map(([x, y]) => `${(x * 1000).toFixed(1)},${(y * 1000).toFixed(1)}`)
                                  .join(" ")}
                                fill="var(--brand-accent)"
                                fillOpacity={0.22}
                                stroke="var(--brand-accent)"
                                strokeWidth="4"
                              />
                            )}
                            {zonePoints.map(([x, y], idx) => (
                              <g key={`${idx}-${x}-${y}`}>
                                <circle
                                  cx={x * 1000}
                                  cy={y * 1000}
                                  r="10"
                                  fill="var(--brand-accent)"
                                  stroke="var(--background)"
                                  strokeWidth="3"
                                />
                              </g>
                            ))}
                          </svg>
                        </div>
                      </div>

                      {/* Thresholds + JSON Coordinate Fallback */}
                      <div className="space-y-3 lg:col-span-5">
                        <div className="grid grid-cols-2 gap-3">
                          <div>
                            <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                              Target Class
                            </label>
                            <input
                              type="text"
                              value={String(draft.config.target_class ?? "person")}
                              onChange={(e) =>
                                updateDraftConfig(mod.module_id, { target_class: e.target.value })
                              }
                              className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                            />
                          </div>
                          <div>
                            <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                              Cooldown (sec)
                            </label>
                            <input
                              type="number"
                              min={0.5}
                              max={300}
                              step="0.5"
                              value={Number(draft.config.cooldown_sec ?? 4)}
                              onChange={(e) =>
                                updateDraftConfig(mod.module_id, {
                                  cooldown_sec: Number(e.target.value),
                                })
                              }
                              className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                            />
                          </div>
                        </div>

                        <div>
                          <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                            Normalized Polygon JSON Fallback ([[x, y], ...])
                          </label>
                          <textarea
                            rows={5}
                            value={draft.polygonJson}
                            onChange={(e) => {
                              const nextText = e.target.value;
                              let parsedPts: Array<[number, number]> | null = null;
                              try {
                                const maybe = JSON.parse(nextText) as unknown;
                                if (Array.isArray(maybe)) {
                                  parsedPts = maybe.filter(
                                    (pt): pt is [number, number] =>
                                      Array.isArray(pt) &&
                                      pt.length === 2 &&
                                      typeof pt[0] === "number" &&
                                      typeof pt[1] === "number" &&
                                      pt[0] >= 0 &&
                                      pt[0] <= 1 &&
                                      pt[1] >= 0 &&
                                      pt[1] <= 1,
                                  );
                                }
                              } catch {
                                parsedPts = null;
                              }
                              setDrafts((prev) => ({
                                ...prev,
                                zone_intrusion: {
                                  ...prev.zone_intrusion,
                                  polygonJson: nextText,
                                  config: parsedPts
                                    ? { ...prev.zone_intrusion.config, polygon: parsedPts }
                                    : prev.zone_intrusion.config,
                                },
                              }));
                            }}
                            className="w-full rounded-lg border border-border bg-surface-input p-2.5 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
                          />
                          <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                            Active points: {zonePoints.length} (minimum 3 normalized coordinates in 0..1)
                          </p>
                        </div>
                      </div>
                    </div>
                  )}
                </Card>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
