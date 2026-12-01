import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Camera,
  Eye,
  Play,
  Radio,
  Search,
  Settings,
  Sparkles,
  Square,
  Video,
} from "lucide-react";
import {
  buildFeedWsUrl,
  buildMjpegUrl,
  buildStreamWsUrl,
  createSource,
  fetchDescriptions,
  fetchEvents,
  startSource,
  stopSource,
} from "../api/client";
import type {
  DescriptionItem,
  EventItem,
  FeedEnvelope,
  HealthInfo,
  SourceItem,
  StreamFrameHeader,
} from "../types/api";
import {
  AIDisclaimerBadge,
  Badge,
  Button,
  Card,
  ErrorBanner,
  MetricTile,
  SectionEyebrow,
} from "../components/ui/Primitives";
import type { NavRoute } from "../components/shell/Sidebar";

interface LiveMonitorPageProps {
  sources: SourceItem[];
  selectedSourceId: string | null;
  onSelectSource: (sourceId: string) => void;
  onSourcesUpdated: () => Promise<void>;
  onNavigate: (route: NavRoute) => void;
  health: HealthInfo | null;
}

export function formatDescriptionAge(timestampMs: number, nowMs: number): string {
  const diffSec = Math.max(0, Math.floor((nowMs - timestampMs) / 1000));
  if (diffSec < 60) return `${diffSec} s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} m ago`;
  const diffHr = Math.floor(diffMin / 60);
  return `${diffHr} h ago`;
}

function formatWebcamError(raw: string): string {
  if (/webcam|camera|index|open/i.test(raw)) {
    return `${raw}. Close other apps using the camera and enable "Let desktop apps access your camera" in Windows Settings > Privacy & security > Camera, or choose another camera index on the Sources page.`;
  }
  return raw;
}

export const LiveMonitorPage: React.FC<LiveMonitorPageProps> = ({
  sources,
  selectedSourceId,
  onSelectSource,
  onSourcesUpdated,
  onNavigate,
}) => {
  const [error, setError] = useState<string | null>(null);
  const [busySourceId, setBusySourceId] = useState<string | null>(null);
  const [streamMode, setStreamMode] = useState<"ws" | "mjpeg">("ws");
  const [wsConnected, setWsConnected] = useState(false);
  const [latestHeader, setLatestHeader] = useState<StreamFrameHeader | null>(null);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [descriptions, setDescriptions] = useState<DescriptionItem[]>([]);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const existingWebcam = useMemo(
    () => sources.find((s) => s.kind === "webcam") ?? null,
    [sources],
  );

  const selectedSource = useMemo(
    () => sources.find((s) => s.id === selectedSourceId) ?? existingWebcam ?? sources[0] ?? null,
    [sources, selectedSourceId, existingWebcam],
  );

  // Load recent persisted events & descriptions when selected source changes
  useEffect(() => {
    let active = true;
    const loadHistory = async () => {
      try {
        const filter = selectedSource ? { source_id: selectedSource.id } : {};
        const [evRows, descRows] = await Promise.all([
          fetchEvents({ ...filter, limit: 30 }),
          fetchDescriptions({ ...filter, limit: 15 }),
        ]);
        if (!active) return;
        setEvents(evRows);
        setDescriptions(descRows);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load live history");
      }
    };
    void loadHistory();
    return () => {
      active = false;
    };
  }, [selectedSource?.id]);

  // Real-time event & VLM scene description feed via WS /ws/feed
  useEffect(() => {
    const ws = new WebSocket(buildFeedWsUrl(selectedSource?.id));
    ws.onmessage = (evt) => {
      try {
        const envelope = JSON.parse(String(evt.data)) as FeedEnvelope;
        if (envelope.kind === "event") {
          const item = envelope.payload as unknown as EventItem;
          setEvents((prev) => {
            if (prev.some((p) => p.id === item.id)) return prev;
            return [item, ...prev].slice(0, 50);
          });
        } else if (envelope.kind === "description") {
          const item = envelope.payload as unknown as DescriptionItem;
          setDescriptions((prev) => {
            if (prev.some((p) => p.id === item.id)) return prev;
            return [item, ...prev].slice(0, 20);
          });
        }
      } catch {
        // Ignore malformed non-JSON messages
      }
    };
    return () => {
      ws.close();
    };
  }, [selectedSource?.id]);

  // Annotated video stream WebSocket -> HTML5 Canvas
  useEffect(() => {
    if (!selectedSource || selectedSource.state !== "connected" || streamMode !== "ws") {
      setWsConnected(false);
      return;
    }

    let cancelled = false;
    const ws = new WebSocket(buildStreamWsUrl(selectedSource.id));
    ws.binaryType = "arraybuffer";

    ws.onopen = () => {
      if (!cancelled) setWsConnected(true);
    };
    ws.onclose = () => {
      if (!cancelled) setWsConnected(false);
    };
    ws.onerror = () => {
      if (!cancelled) setWsConnected(false);
    };
    ws.onmessage = async (event) => {
      if (cancelled || !(event.data instanceof ArrayBuffer)) return;
      const buf = event.data;
      if (buf.byteLength < 4) return;

      const view = new DataView(buf);
      const headerLen = view.getUint32(0, false);
      if (buf.byteLength < 4 + headerLen) return;

      try {
        const headerBytes = new Uint8Array(buf, 4, headerLen);
        const parsedHeader = JSON.parse(
          new TextDecoder().decode(headerBytes),
        ) as StreamFrameHeader;
        setLatestHeader(parsedHeader);
      } catch {
        return;
      }

      const jpegSlice = new Uint8Array(buf, 4 + headerLen);
      const blob = new Blob([jpegSlice], { type: "image/jpeg" });
      try {
        const bitmap = await createImageBitmap(blob);
        const canvas = canvasRef.current;
        if (canvas && !cancelled) {
          if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
            canvas.width = bitmap.width;
            canvas.height = bitmap.height;
          }
          const ctx = canvas.getContext("2d");
          ctx?.drawImage(bitmap, 0, 0);
        }
        bitmap.close();
      } catch {
        // Skip decode error if tab backgrounded or cancelled
      }
    };

    return () => {
      cancelled = true;
      ws.close();
    };
  }, [selectedSource?.id, selectedSource?.state, streamMode]);

  const handleStartOrToggleWebcam = async () => {
    setError(null);
    setBusySourceId("__webcam__");
    try {
      if (existingWebcam) {
        if (existingWebcam.state === "connected") {
          await stopSource(existingWebcam.id);
        } else {
          const started = await startSource(existingWebcam.id);
          if (started.last_error) {
            setError(formatWebcamError(started.last_error));
          }
          onSelectSource(existingWebcam.id);
        }
      } else {
        const created = await createSource({
          name: "Webcam",
          kind: "webcam",
          uri: "0",
          enabled: true,
          frame_skip: 1,
          loop_file: false,
        });
        onSelectSource(created.id);
        if (created.last_error) {
          setError(formatWebcamError(created.last_error));
        }
      }
      await onSourcesUpdated();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not open webcam (camera 0)";
      setError(formatWebcamError(msg));
    } finally {
      setBusySourceId(null);
    }
  };

  const handleToggleRun = async (src: SourceItem) => {
    setError(null);
    setBusySourceId(src.id);
    try {
      if (src.state === "connected") {
        await stopSource(src.id);
      } else {
        const started = await startSource(src.id);
        if (started.last_error && src.kind === "webcam") {
          setError(formatWebcamError(started.last_error));
        }
      }
      await onSourcesUpdated();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to toggle source";
      setError(src.kind === "webcam" ? formatWebcamError(msg) : msg);
    } finally {
      setBusySourceId(null);
    }
  };

  const latestDescription = descriptions[0] ?? null;

  // Empty Studio Hero matching Arch-Nemesis `/` (`arch_01_home_desktop.png`)
  if (!selectedSource) {
    return (
      <div className="my-auto flex min-h-screen w-full flex-col items-center justify-center px-6 py-8">
        <SectionEyebrow>LIVE VISION STUDIO</SectionEyebrow>

        <h1 className="mt-4 text-center text-4xl font-semibold tracking-tight leading-[1.12] sm:text-5xl md:text-6xl">
          <span className="block text-[var(--text-primary)]">What are we</span>
          <span className="block bg-gradient-to-r from-[#ECFDF5] via-[#86EFAC] to-[#10B981] bg-clip-text text-transparent">
            watching today?
          </span>
        </h1>

        <p className="mt-3 max-w-2xl text-center text-sm leading-relaxed text-[var(--text-secondary)]/85 md:text-base">
          Watch your camera live, spot people and objects in real time, and search what happened.
        </p>

        {error && (
          <div className="mt-5 w-full max-w-2xl">
            <ErrorBanner message={error} onDismiss={() => setError(null)} />
          </div>
        )}

        {/* Primary Webcam Launcher Card matching Arch-Nemesis composer geometry */}
        <div className="mt-8 w-full max-w-2xl rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-panel)] p-3 shadow-[var(--shadow-card)]">
          <div className="flex items-center gap-3 rounded-lg bg-[var(--bg-canvas)]/75 px-3.5 py-2.5">
            <Eye className="size-4 shrink-0 text-[var(--accent-primary)]" />
            <span className="text-sm text-[var(--text-secondary)]/85">
              Start your webcam in one click, or connect an IP camera or video file.
            </span>
          </div>

          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-2.5">
            <button
              type="button"
              onClick={() => onNavigate("/sources")}
              className="font-mono text-[11px] text-[var(--text-secondary)] underline-offset-4 hover:text-[var(--text-primary)] hover:underline cursor-pointer"
            >
              Add other source
            </button>
            <Button
              onClick={handleStartOrToggleWebcam}
              disabled={busySourceId === "__webcam__"}
            >
              <Camera className="size-3.5" />
              {busySourceId === "__webcam__" ? "Starting webcam..." : "Start webcam"}
            </Button>
          </div>
        </div>

        {/* Hairline Divider */}
        <div className="my-7 flex w-full max-w-2xl items-center gap-3">
          <div className="h-px flex-1 bg-[var(--border-subtle)]" />
          <span className="font-mono text-[10px] tracking-widest text-[var(--text-secondary)]/70 uppercase">
            QUICK NAVIGATION
          </span>
          <div className="h-px flex-1 bg-[var(--border-subtle)]" />
        </div>

        {/* 3 Starter Shortcut Pills matching Arch-Nemesis */}
        <div className="grid w-full max-w-2xl grid-cols-1 gap-2.5 sm:grid-cols-3">
          {[
            { label: "Add camera or video", route: "/sources" as NavRoute, icon: Camera },
            { label: "Search & ask AI", route: "/events" as NavRoute, icon: Search },
            { label: "Detection & AI settings", route: "/settings" as NavRoute, icon: Settings },
          ].map(({ label, route, icon: Icon }) => (
            <button
              key={route}
              type="button"
              onClick={() => onNavigate(route)}
              className="flex h-10 items-center justify-between gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-panel)]/90 px-3 text-xs text-[var(--text-secondary)] transition-colors hover:border-[var(--accent-primary)]/50 hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <span className="flex min-w-0 items-center gap-2">
                <Icon className="size-3.5 shrink-0 text-[var(--accent-primary)]" />
                <span className="truncate">{label}</span>
              </span>
              <ArrowUpRight className="size-3.5 shrink-0 opacity-60" />
            </button>
          ))}
        </div>

        <p className="mt-8 font-mono text-[11px] tracking-widest text-[var(--text-secondary)]/65 uppercase">
          CAPTURE → DETECT → NARRATE
        </p>
      </div>
    );
  }

  // Active Live Stream Workspace
  return (
    <div className="mx-auto max-w-6xl space-y-6 px-6 pt-14 pb-10">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-[var(--text-primary)]">
            Live Monitor
          </h1>
          <p className="mt-1 font-mono text-xs text-[var(--text-secondary)]">
            Watch your live camera view, see AI scene notes, and review detected events.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant={existingWebcam?.state === "connected" ? "secondary" : "primary"}
            onClick={handleStartOrToggleWebcam}
            disabled={busySourceId === "__webcam__"}
          >
            <Camera className="size-3.5" />
            {existingWebcam?.state === "connected" ? "Stop webcam" : "Start webcam"}
          </Button>
          <Button variant="outline" onClick={() => onNavigate("/sources")}>
            Add other source
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      {selectedSource.kind === "webcam" &&
        selectedSource.last_error &&
        !error && (
          <ErrorBanner message={formatWebcamError(selectedSource.last_error)} />
        )}

      {/* Source Selector Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {sources.map((src) => {
            const selected = selectedSource.id === src.id;
            return (
              <button
                key={src.id}
                type="button"
                onClick={() => onSelectSource(src.id)}
                className={[
                  "inline-flex h-8 items-center gap-2 rounded-lg border px-3 font-mono text-xs transition-colors cursor-pointer",
                  selected
                    ? "border-[var(--accent-primary)]/60 bg-[var(--bg-surface)] font-semibold text-[var(--text-primary)]"
                    : "border-[var(--border-subtle)] bg-[var(--bg-panel)] text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]",
                ].join(" ")}
              >
                <Video className="size-3.5 text-[var(--accent-primary)]" />
                <span>{src.name}</span>
                <span className="rounded-full bg-[var(--bg-canvas)] px-1.5 py-0.5 text-[10px] uppercase">
                  {src.state}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant={streamMode === "ws" ? "primary" : "outline"}
            size="sm"
            onClick={() => setStreamMode("ws")}
          >
            WebSocket
          </Button>
          <Button
            variant={streamMode === "mjpeg" ? "primary" : "outline"}
            size="sm"
            onClick={() => setStreamMode("mjpeg")}
          >
            MJPEG
          </Button>
          <Button
            variant={selectedSource.state === "connected" ? "secondary" : "primary"}
            size="sm"
            disabled={busySourceId === selectedSource.id}
            onClick={() => handleToggleRun(selectedSource)}
          >
            {selectedSource.state === "connected" ? (
              <>
                <Square className="size-3" /> Stop Feed
              </>
            ) : (
              <>
                <Play className="size-3" /> Start Feed
              </>
            )}
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left 8 Columns: Live Video Canvas + VLM Scene Narration */}
        <div className="space-y-4 lg:col-span-8">
          <Card className="overflow-hidden p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Badge tone={selectedSource.state === "connected" ? "emerald" : "surface"}>
                  <Radio className="size-3" />
                  {selectedSource.state.toUpperCase()}
                </Badge>
                <span className="font-mono text-xs font-medium text-[var(--text-primary)]">
                  {selectedSource.name}
                </span>
                <span className="font-mono text-[11px] text-[var(--text-secondary)]">
                  {streamMode === "ws"
                    ? wsConnected
                      ? "WS Binary Live"
                      : "WS Idle"
                    : "MJPEG Fallback"}
                </span>
              </div>
              <span className="font-mono text-[11px] text-[var(--text-secondary)]">
                Boxes: #10B981 · Labels: #ECFDF5
              </span>
            </div>

            <div className="relative flex aspect-video w-full items-center justify-center overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
              {selectedSource.state !== "connected" ? (
                <div className="max-w-md px-6 text-center">
                  <p className="text-sm font-medium text-[var(--text-primary)]">
                    {selectedSource.state === "error"
                      ? "Could not open camera feed"
                      : `Source is currently ${selectedSource.state}`}
                  </p>
                  <p className="mt-1 font-mono text-xs text-[var(--text-secondary)]">
                    {selectedSource.state === "error"
                      ? selectedSource.last_error
                        ? selectedSource.kind === "webcam"
                          ? formatWebcamError(selectedSource.last_error)
                          : selectedSource.last_error
                        : 'Close other apps using the camera and enable "Let desktop apps access your camera" in Windows Settings > Privacy & security > Camera.'
                      : 'Click "Start Feed" above to begin real-time capture & detection.'}
                  </p>
                </div>
              ) : streamMode === "ws" ? (
                <canvas ref={canvasRef} className="max-h-full max-w-full object-contain" />
              ) : (
                <img
                  src={buildMjpegUrl(selectedSource.id)}
                  alt={`${selectedSource.name} live stream`}
                  className="max-h-full max-w-full object-contain"
                />
              )}
            </div>

            {/* Telemetry strip */}
            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
              <MetricTile
                label="Capture FPS"
                value={(latestHeader?.capture_fps ?? selectedSource.capture_fps).toFixed(1)}
              />
              <MetricTile
                label="Detection FPS"
                value={(latestHeader?.detection_fps ?? selectedSource.detection_fps).toFixed(1)}
                highlight
              />
              <MetricTile
                label="Active Tracks"
                value={latestHeader?.active_tracks ?? selectedSource.active_tracks}
                highlight
              />
              <MetricTile
                label="Dropped Frames"
                value={latestHeader?.dropped_frames ?? selectedSource.dropped_frames}
              />
              <MetricTile label="Frame #" value={latestHeader?.frame_id ?? "—"} />
            </div>
          </Card>

          {/* AI Scene Description Panel */}
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
              <div className="flex items-center gap-2">
                <Sparkles className="size-4 text-[var(--accent-primary)]" />
                <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                  Latest AI Scene Narration
                </h2>
              </div>
              <AIDisclaimerBadge
                text={
                  latestDescription?.disclaimer ??
                  "AI-generated description; may be inaccurate."
                }
              />
            </div>

            {latestDescription ? (
              <div className="mt-3 space-y-3">
                <p className="text-sm leading-relaxed text-[var(--text-primary)]">
                  {latestDescription.summary}
                </p>
                <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-[var(--text-secondary)]">
                  <Badge tone="surface">
                    {latestDescription.provider} / {latestDescription.model}
                  </Badge>
                  <Badge tone="emerald">
                    {formatDescriptionAge(latestDescription.timestamp_ms, nowMs)}
                  </Badge>
                  <span>Latency: {latestDescription.latency_ms} ms</span>
                  <span>·</span>
                  <span>{new Date(latestDescription.timestamp_ms).toLocaleTimeString()}</span>
                </div>

                {descriptions.length > 1 && (
                  <div className="border-t border-[var(--border-subtle)] pt-3">
                    <div className="mb-2 font-mono text-[10px] tracking-wider text-[var(--text-secondary)] uppercase">
                      Recent Scene Notes
                    </div>
                    <div className="space-y-1.5">
                      {descriptions.slice(1, 4).map((desc) => (
                        <div
                          key={desc.id}
                          className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/60 px-3 py-2 text-xs text-[var(--text-secondary)]"
                        >
                          <div className="mb-1 flex flex-wrap items-center gap-2 font-mono text-[10px]">
                            <span className="text-[var(--accent-bright)]">
                              {formatDescriptionAge(desc.timestamp_ms, nowMs)}
                            </span>
                            <span>·</span>
                            <span>{desc.latency_ms} ms</span>
                            <span>·</span>
                            <span>{new Date(desc.timestamp_ms).toLocaleTimeString()}</span>
                          </div>
                          <p className="text-[var(--text-primary)]">{desc.summary}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <p className="mt-3 font-mono text-xs text-[var(--text-secondary)]">
                Waiting for the AI worker to describe the active scene.
              </p>
            )}
          </Card>
        </div>

        {/* Right 4 Columns: Real-Time Event Timeline */}
        <Card className="flex flex-col p-4 lg:col-span-4">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
            <div className="flex items-center gap-2">
              <Activity className="size-4 text-[var(--accent-primary)]" />
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                Live Event Timeline
              </h2>
            </div>
            <Badge tone="outline">{events.length} events</Badge>
          </div>

          <div className="sidebar-scrollbar mt-3 max-h-[620px] flex-1 space-y-2 overflow-y-auto pr-1">
            {events.length === 0 ? (
              <div className="rounded-lg border border-dashed border-[var(--border-subtle)] p-6 text-center font-mono text-xs text-[var(--text-secondary)]">
                No events recorded for this source yet. Start the feed to capture track transitions.
              </div>
            ) : (
              events.map((ev) => (
                <div
                  key={ev.id}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/60 p-2.5 transition-colors hover:border-[var(--accent-primary)]/50"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone={ev.module_id.startsWith("core") ? "surface" : "lime"}>
                      {ev.event_type}
                    </Badge>
                    <span className="font-mono text-[10px] text-[var(--text-secondary)]">
                      {new Date(ev.timestamp_ms).toLocaleTimeString()}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs font-medium text-[var(--text-primary)]">
                    {ev.label}
                  </p>
                  <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-[var(--text-secondary)]">
                    <span>
                      {ev.module_id} · conf {(ev.confidence * 100).toFixed(0)}%
                    </span>
                    {ev.track_id !== null && (
                      <span className="text-[var(--accent-bright)]">#{ev.track_id}</span>
                    )}
                  </div>
                  {ev.evidence_url && (
                    <img
                      src={ev.evidence_url}
                      alt={ev.label}
                      className="mt-2 h-24 w-full rounded-md border border-[var(--border-subtle)] object-cover"
                      loading="lazy"
                    />
                  )}
                </div>
              ))
            )}
          </div>
        </Card>
      </div>
    </div>
  );
};
