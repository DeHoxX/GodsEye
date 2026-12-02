import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Camera,
  Eye,
  Radio,
  Search,
  Settings,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import {
  buildFeedWsUrl,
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
  const [wsConnected, setWsConnected] = useState(false);
  const [latestHeader, setLatestHeader] = useState<StreamFrameHeader | null>(null);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [descriptions, setDescriptions] = useState<DescriptionItem[]>([]);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [otherKind, setOtherKind] = useState<"file" | "rtsp">("file");
  const [otherName, setOtherName] = useState("");
  const [otherUri, setOtherUri] = useState("");
  const [otherBusy, setOtherBusy] = useState(false);
  const [otherError, setOtherError] = useState<string | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const existingWebcam = useMemo(
    () =>
      sources.find((s) => s.kind === "webcam" && s.uri.trim() === "0") ??
      sources.find((s) => s.kind === "webcam") ??
      null,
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
    if (!selectedSource || selectedSource.state !== "connected") {
      setWsConnected(false);
      setLatestHeader(null);
      return;
    }

    setLatestHeader(null);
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
      setLatestHeader(null);
      ws.close();
    };
  }, [selectedSource?.id, selectedSource?.state]);

  const handleStartWebcam = async () => {
    setError(null);
    setBusySourceId("__webcam__");
    try {
      if (existingWebcam) {
        onSelectSource(existingWebcam.id);
        if (existingWebcam.state !== "connected") {
          const started = await startSource(existingWebcam.id);
          if (started.last_error) {
            setError(formatWebcamError(started.last_error));
          }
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

  const handleStopSelected = async () => {
    if (!selectedSource) return;
    setError(null);
    setBusySourceId(selectedSource.id);
    try {
      await stopSource(selectedSource.id);
      await onSourcesUpdated();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to stop source";
      setError(selectedSource.kind === "webcam" ? formatWebcamError(msg) : msg);
    } finally {
      setBusySourceId(null);
    }
  };

  const openAddOtherSourceModal = () => {
    setOtherError(null);
    setAddModalOpen(true);
  };

  const handleAddOtherSourceSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedUri = otherUri.trim();
    if (!trimmedUri) {
      setOtherError(
        otherKind === "file"
          ? "Enter a local video file path."
          : "Enter an RTSP stream URL.",
      );
      return;
    }

    setOtherError(null);
    setOtherBusy(true);
    try {
      const fallbackName = otherKind === "file" ? "Video File" : "IP Camera";
      const created = await createSource({
        name: otherName.trim() || fallbackName,
        kind: otherKind,
        uri: trimmedUri,
        enabled: true,
        frame_skip: 1,
        loop_file: otherKind === "file",
      });
      onSelectSource(created.id);
      await onSourcesUpdated();
      setAddModalOpen(false);
      setOtherName("");
      setOtherUri("");
    } catch (err) {
      setOtherError(err instanceof Error ? err.message : "Failed to add source");
    } finally {
      setOtherBusy(false);
    }
  };

  const addSourceModal = addModalOpen ? (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="add-other-source-title"
    >
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-5 text-foreground shadow-lg">
        <div className="flex items-start justify-between gap-3 border-b border-border/60 pb-3">
          <div>
            <h2
              id="add-other-source-title"
              className="font-heading text-base font-semibold text-foreground"
            >
              Add other source
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Connect a local video file or live RTSP stream to monitor.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setAddModalOpen(false)}
            aria-label="Close dialog"
            className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground cursor-pointer"
          >
            <X className="size-4" />
          </button>
        </div>

        <form onSubmit={handleAddOtherSourceSubmit} className="mt-4 space-y-4">
          {otherError && (
            <ErrorBanner message={otherError} onDismiss={() => setOtherError(null)} />
          )}

          <div>
            <span className="mb-1.5 block font-mono text-[11px] text-muted-foreground uppercase">
              Source type
            </span>
            <div className="grid grid-cols-2 gap-2">
              {(
                [
                  { id: "file", label: "Video file" },
                  { id: "rtsp", label: "RTSP URL" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => {
                    setOtherKind(opt.id);
                    setOtherError(null);
                  }}
                  className={[
                    "h-9 rounded-lg border px-3 font-mono text-xs font-medium transition-colors cursor-pointer",
                    otherKind === opt.id
                      ? "border-brand-accent/70 bg-secondary text-foreground"
                      : "border-border bg-surface text-muted-foreground hover:text-foreground",
                  ].join(" ")}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label
              htmlFor="other-source-uri"
              className="mb-1.5 block font-mono text-[11px] text-muted-foreground uppercase"
            >
              {otherKind === "file" ? "Video file path" : "RTSP URL"}
            </label>
            <input
              id="other-source-uri"
              type="text"
              value={otherUri}
              onChange={(e) => setOtherUri(e.target.value)}
              placeholder={
                otherKind === "file"
                  ? "E:\\GodsEye\\data\\sample_videos\\test.mp4"
                  : "rtsp://user:pass@192.168.1.10:554/stream1"
              }
              className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:border-brand-accent focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="other-source-name"
              className="mb-1.5 block font-mono text-[11px] text-muted-foreground uppercase"
            >
              Name
            </label>
            <input
              id="other-source-name"
              type="text"
              value={otherName}
              onChange={(e) => setOtherName(e.target.value)}
              placeholder={otherKind === "file" ? "Test Video" : "Front Gate"}
              className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:border-brand-accent focus:outline-none"
            />
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-border/60 pt-3">
            <Button
              type="button"
              variant="outline"
              onClick={() => setAddModalOpen(false)}
              disabled={otherBusy}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={otherBusy}>
              {otherBusy ? "Starting..." : "Start source"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  ) : null;

  const latestDescription = descriptions[0] ?? null;

  // Empty Studio Hero matching Arch-Nemesis `/`
  if (!selectedSource) {
    return (
      <>
        <div className="my-auto flex min-h-screen w-full flex-col items-center justify-center px-6 py-8">
          <SectionEyebrow>LIVE VISION STUDIO</SectionEyebrow>

          <h1 className="mt-4 text-center font-heading text-4xl font-semibold tracking-tight leading-[1.12] sm:text-5xl md:text-6xl">
            <span className="block text-foreground">What are we</span>
            <span className="block bg-gradient-to-r from-[#C95F2B] to-[#B94E25] dark:bg-gradient-to-b dark:from-[#d3e1dd] dark:via-[#b7c6c2] dark:to-[#98aba6] bg-clip-text text-transparent font-semibold">
              watching today?
            </span>
          </h1>

          <p className="mt-3 max-w-2xl text-center text-sm leading-relaxed text-text-muted dark:text-muted-foreground md:text-base">
            Watch your camera live, spot people and objects in real time, and search what happened.
          </p>

          {error && (
            <div className="mt-5 w-full max-w-2xl">
              <ErrorBanner message={error} onDismiss={() => setError(null)} />
            </div>
          )}

          {/* Primary Webcam Launcher Card matching Arch-Nemesis composer geometry */}
          <div className="mt-8 w-full max-w-2xl rounded-xl border border-[#E87532] bg-surface-input dark:border-white/10 dark:bg-[#161618] p-3 shadow-xs transition-colors">
            <div className="flex items-center gap-3 rounded-lg bg-surface dark:bg-[#161618] px-3.5 py-2.5">
              <Eye className="size-4 shrink-0 text-rust dark:text-brand-accent" />
              <span className="text-sm text-muted-foreground">
                Start your webcam in one click, or connect an IP camera or video file.
              </span>
            </div>

            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-line dark:border-border/40 pt-2.5">
              <button
                type="button"
                onClick={openAddOtherSourceModal}
                className="font-mono text-[11px] text-muted-foreground underline-offset-4 hover:text-foreground hover:underline cursor-pointer"
              >
                Add other source
              </button>
              <Button
                onClick={handleStartWebcam}
                disabled={busySourceId === "__webcam__"}
              >
                <Camera className="size-3.5" />
                {busySourceId === "__webcam__" ? "Starting webcam..." : "Start webcam"}
              </Button>
            </div>
          </div>

          {/* Hairline Divider */}
          <div className="my-7 flex w-full max-w-2xl items-center gap-3 text-[10px] font-mono tracking-widest text-rust dark:text-muted-foreground uppercase">
            <div className="h-px flex-1 bg-line dark:bg-border/40" />
            <span>QUICK NAVIGATION</span>
            <div className="h-px flex-1 bg-line dark:bg-border/40" />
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
                className="flex h-10 items-center justify-between gap-2 rounded-lg border border-border bg-card px-3 text-xs text-muted-foreground transition-colors hover:border-brand-accent/60 hover:bg-hover hover:text-foreground cursor-pointer"
              >
                <span className="flex min-w-0 items-center gap-2">
                  <Icon className="size-3.5 shrink-0 text-rust dark:text-brand-accent" />
                  <span className="truncate">{label}</span>
                </span>
                <ArrowUpRight className="size-3.5 shrink-0 opacity-60" />
              </button>
            ))}
          </div>

          <p className="mt-8 font-mono text-[11px] tracking-widest text-muted-foreground uppercase">
            CAPTURE → DETECT → NARRATE
          </p>
        </div>
        {addSourceModal}
      </>
    );
  }

  // Active Live Stream Workspace
  return (
    <>
      <div className="mx-auto max-w-6xl space-y-3 px-6 pt-12 pb-4">
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border/60 pb-3">
          <div>
            <h1 className="font-heading text-2xl font-bold tracking-tight text-foreground">
              Live Monitor
            </h1>
            <p className="mt-1 font-mono text-xs text-muted-foreground">
              Watch your live camera view, see AI scene notes, and review detected events.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {selectedSource.state === "connected" ? (
              <Button
                variant="secondary"
                onClick={handleStopSelected}
                disabled={busySourceId === selectedSource.id}
              >
                <Square className="size-3.5" />
                Stop
              </Button>
            ) : (
              <Button
                onClick={handleStartWebcam}
                disabled={busySourceId === "__webcam__"}
              >
                <Camera className="size-3.5" />
                {busySourceId === "__webcam__" ? "Starting webcam..." : "Start webcam"}
              </Button>
            )}
            <Button variant="outline" onClick={openAddOtherSourceModal}>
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

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Left 8 Columns: Live Video Canvas + VLM Scene Narration */}
          <div className="space-y-3 lg:col-span-8">
            <Card className="overflow-hidden p-3.5">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Badge
                    tone={
                      selectedSource.state === "connected"
                        ? "success"
                        : selectedSource.state === "error"
                          ? "destructive"
                          : "surface"
                    }
                  >
                    <Radio className="size-3" />
                    {selectedSource.state.toUpperCase()}
                  </Badge>
                  <span className="font-mono text-xs font-medium text-foreground">
                    {selectedSource.name}
                  </span>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {wsConnected ? "WS Binary Live" : "WS Idle"}
                  </span>
                </div>
              </div>

              <div className="relative flex aspect-video max-h-[34vh] w-full items-center justify-center overflow-hidden rounded-lg border border-border bg-page-bg">
                {selectedSource.state !== "connected" ? (
                  <div className="max-w-md px-6 text-center">
                    <p className="text-sm font-medium text-foreground">
                      {selectedSource.state === "error"
                        ? "Could not open camera feed"
                        : `Source is currently ${selectedSource.state}`}
                    </p>
                    <p className="mt-1 font-mono text-xs text-muted-foreground">
                      {selectedSource.state === "error"
                        ? selectedSource.last_error
                          ? selectedSource.kind === "webcam"
                            ? formatWebcamError(selectedSource.last_error)
                            : selectedSource.last_error
                          : 'Close other apps using the camera and enable "Let desktop apps access your camera" in Windows Settings > Privacy & security > Camera.'
                        : 'Click "Start webcam" or "Add other source" above to begin real-time capture & detection.'}
                    </p>
                  </div>
                ) : (
                  <canvas ref={canvasRef} className="max-h-full max-w-full object-contain" />
                )}
              </div>

              {/* Telemetry strip (4 stats) */}
              <div className="mt-2.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
                <MetricTile
                  label="Capture FPS"
                  value={
                    selectedSource.state === "connected"
                      ? (latestHeader?.capture_fps ?? selectedSource.capture_fps).toFixed(1)
                      : "–"
                  }
                />
                <MetricTile
                  label="Detection FPS"
                  value={
                    selectedSource.state === "connected"
                      ? (latestHeader?.detection_fps ?? selectedSource.detection_fps).toFixed(1)
                      : "–"
                  }
                  highlight={selectedSource.state === "connected"}
                />
                <MetricTile
                  label="Active Tracks"
                  value={
                    selectedSource.state === "connected"
                      ? (latestHeader?.active_tracks ?? selectedSource.active_tracks)
                      : "–"
                  }
                  highlight={selectedSource.state === "connected"}
                />
                <MetricTile
                  label="Dropped Frames"
                  value={
                    selectedSource.state === "connected"
                      ? (latestHeader?.dropped_frames ?? selectedSource.dropped_frames)
                      : "–"
                  }
                />
              </div>
            </Card>

          {/* AI Scene Description Panel */}
          <Card className="p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2">
              <div className="flex items-center gap-2">
                <Sparkles className="size-4 text-rust dark:text-brand-accent" />
                <h2 className="text-sm font-semibold text-foreground">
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
              <div className="mt-2.5 space-y-2">
                <p className="text-sm leading-relaxed text-foreground">
                  {latestDescription.summary}
                </p>
                <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-muted-foreground">
                  <Badge tone="surface">
                    {latestDescription.provider} / {latestDescription.model}
                  </Badge>
                  <Badge tone="accent">
                    {formatDescriptionAge(latestDescription.timestamp_ms, nowMs)}
                  </Badge>
                  <span>Latency: {latestDescription.latency_ms} ms</span>
                  <span>·</span>
                  <span>{new Date(latestDescription.timestamp_ms).toLocaleTimeString()}</span>
                </div>

                {descriptions.length > 1 && (
                  <div className="border-t border-border/60 pt-2">
                    <div className="mb-1.5 font-mono text-[10px] tracking-wider text-muted-foreground uppercase">
                      Recent Scene Notes
                    </div>
                    <div className="space-y-1.5">
                      {descriptions.slice(1, 4).map((desc) => (
                        <div
                          key={desc.id}
                          className="rounded-lg border border-border bg-surface px-2.5 py-1.5 text-xs text-muted-foreground"
                        >
                          <div className="mb-1 flex flex-wrap items-center gap-2 font-mono text-[10px]">
                            <span className="text-rust dark:text-brand-accent">
                              {formatDescriptionAge(desc.timestamp_ms, nowMs)}
                            </span>
                            <span>·</span>
                            <span>{desc.latency_ms} ms</span>
                            <span>·</span>
                            <span>{new Date(desc.timestamp_ms).toLocaleTimeString()}</span>
                          </div>
                          <p className="text-foreground">{desc.summary}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <p className="mt-3 font-mono text-xs text-muted-foreground">
                Waiting for the AI worker to describe the active scene.
              </p>
            )}
          </Card>
        </div>

        {/* Right 4 Columns: Real-Time Event Timeline */}
        <div className="lg:relative lg:col-span-4">
          <Card className="flex h-[520px] flex-col p-4 lg:absolute lg:inset-0 lg:h-auto">
            <div className="flex items-center justify-between border-b border-border/60 pb-3">
              <div className="flex items-center gap-2">
                <Activity className="size-4 text-rust dark:text-brand-accent" />
                <h2 className="text-sm font-semibold text-foreground">
                  Live Event Timeline
                </h2>
              </div>
              <Badge tone="outline">{events.length} events</Badge>
            </div>

            <div className="sidebar-scrollbar mt-3 min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
            {events.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-6 text-center font-mono text-xs text-muted-foreground">
                No events recorded for this source yet. Start the feed to capture track transitions.
              </div>
            ) : (
              events.map((ev) => (
                <div
                  key={ev.id}
                  className="rounded-lg border border-border bg-surface p-2.5 transition-colors hover:border-brand-accent/60"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone={ev.module_id.startsWith("core") ? "surface" : "accent"}>
                      {ev.event_type}
                    </Badge>
                    <span className="font-mono text-[10px] text-muted-foreground">
                      {new Date(ev.timestamp_ms).toLocaleTimeString()}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs font-medium text-foreground">
                    {ev.label}
                  </p>
                  <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-muted-foreground">
                    <span>
                      {ev.module_id} · conf {(ev.confidence * 100).toFixed(0)}%
                    </span>
                    {ev.track_id !== null && (
                      <span className="text-rust dark:text-brand-accent">#{ev.track_id}</span>
                    )}
                  </div>
                  {ev.evidence_url && (
                    <img
                      src={ev.evidence_url}
                      alt={ev.label}
                      className="mt-2 h-24 w-full rounded-md border border-border object-cover"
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
    </div>
    {addSourceModal}
    </>
  );
};
