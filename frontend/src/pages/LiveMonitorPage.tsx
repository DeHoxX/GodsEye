import React, { useEffect, useMemo, useRef, useState } from "react";
import { X } from "lucide-react";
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
  Button,
  Card,
  ErrorBanner,
} from "../components/ui/Primitives";
import type { NavRoute } from "../components/shell/Sidebar";

const NARRATION_HISTORY = 6;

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

function formatObjectClass(raw: string | null | undefined, fallbackLabel = ""): string {
  const candidate = (raw || "").trim() || (fallbackLabel.match(/^([a-zA-Z_ ]+?)\s+#\d+/)?.[1] ?? "");
  const clean = candidate.replace(/_/g, " ").trim();
  if (!clean) return "Object";
  return clean.charAt(0).toUpperCase() + clean.slice(1).toLowerCase();
}

function formatPlainEventTitle(ev: EventItem): string {
  const cls = formatObjectClass(ev.object_class, ev.label);
  const meta = ev.metadata ?? {};

  if (ev.event_type === "entered") {
    return `${cls} entered`;
  }
  if (ev.event_type === "left") {
    return `${cls} left`;
  }
  if (ev.event_type === "count_changed") {
    const prevPerson = meta.previous_person_count;
    const currPerson = meta.current_person_count;
    const prevTotal = meta.previous_total_count;
    const currTotal = meta.current_total_count;
    if (
      typeof prevPerson === "number" &&
      typeof currPerson === "number" &&
      prevPerson !== currPerson
    ) {
      return `Count changed ${prevPerson} → ${currPerson}`;
    }
    if (typeof prevTotal === "number" && typeof currTotal === "number") {
      return `Count changed ${prevTotal} → ${currTotal}`;
    }
    const m = ev.label.match(/from\s+(\d+)\s+to\s+(\d+)/i);
    if (m) return `Count changed ${m[1]} → ${m[2]}`;
    return "Count changed";
  }
  if (ev.event_type === "object_stationary") {
    const secs =
      typeof meta.stationary_seconds === "number"
        ? Math.round(meta.stationary_seconds)
        : Number(ev.label.match(/for\s+([0-9.]+)\s*s/i)?.[1] ?? NaN);
    return Number.isFinite(secs) ? `${cls} stationary ${secs} s` : `${cls} stationary`;
  }
  if (ev.event_type === "loitering_detected") {
    const secs =
      typeof meta.dwell_seconds === "number"
        ? Math.round(meta.dwell_seconds)
        : Number(ev.label.match(/for\s+([0-9.]+)\s*s/i)?.[1] ?? NaN);
    return Number.isFinite(secs) ? `${cls} loitering ${secs} s` : `${cls} loitering`;
  }
  if (ev.event_type === "zone_intrusion") {
    return `${cls} entered zone`;
  }
  if (ev.event_type === "person_count_threshold") {
    const count = typeof meta.count === "number" ? meta.count : null;
    const target = (ev.object_class || "person").toLowerCase();
    if (count !== null) return `${count} ${target} in view`;
  }
  return ev.label.replace(/\s+#\d+/g, "");
}

function firstSentence(text: string): string {
  const trimmed = text.trim();
  if (!trimmed) return "";
  const match = trimmed.match(/^[^.!?]+[.!?]?/);
  return match ? match[0].trim() : trimmed;
}

function formatSourceStatusLabel(state: SourceItem["state"]): string {
  switch (state) {
    case "connected":
      return "Connected";
    case "connecting":
      return "Connecting";
    case "reconnecting":
      return "Reconnecting";
    case "error":
      return "Error";
    case "offline":
      return "Offline";
    case "stopped":
      return "Stopped";
    default:
      return "Idle";
  }
}

export const LiveMonitorPage: React.FC<LiveMonitorPageProps> = ({
  sources,
  selectedSourceId,
  onSelectSource,
  onSourcesUpdated,
  onNavigate: _onNavigate,
}) => {
  const [error, setError] = useState<string | null>(null);
  const [busySourceId, setBusySourceId] = useState<string | null>(null);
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

  const runStartedMs = useMemo(() => {
    if (!selectedSource || selectedSource.state !== "connected" || !selectedSource.started_at) {
      return null;
    }
    const parsed = Date.parse(selectedSource.started_at);
    return Number.isFinite(parsed) ? parsed : null;
  }, [selectedSource?.id, selectedSource?.state, selectedSource?.started_at]);

  // Load current-run events & scene descriptions (when connected) for active source
  useEffect(() => {
    let active = true;
    const loadHistory = async () => {
      if (!selectedSource || runStartedMs === null) {
        setEvents([]);
        setDescriptions([]);
        return;
      }
      try {
        const [evRows, descRows] = await Promise.all([
          fetchEvents({ source_id: selectedSource.id, from_ts_ms: runStartedMs, limit: 30 }),
          fetchDescriptions({
            source_id: selectedSource.id,
            from_ts_ms: runStartedMs,
            limit: NARRATION_HISTORY,
          }),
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
  }, [selectedSource?.id, selectedSource?.state, runStartedMs]);

  // Real-time event & VLM scene description feed via WS /ws/feed
  useEffect(() => {
    if (!selectedSource) return;
    const ws = new WebSocket(buildFeedWsUrl(selectedSource.id));
    ws.onmessage = (evt) => {
      try {
        const envelope = JSON.parse(String(evt.data)) as FeedEnvelope;
        if (envelope.kind === "event") {
          if (runStartedMs === null) return;
          const item = envelope.payload as unknown as EventItem;
          if (item.source_id !== selectedSource.id || item.timestamp_ms < runStartedMs) {
            return;
          }
          setEvents((prev) => {
            if (prev.some((p) => p.id === item.id)) return prev;
            return [item, ...prev].slice(0, 50);
          });
        } else if (envelope.kind === "description") {
          if (runStartedMs === null) return;
          const item = envelope.payload as unknown as DescriptionItem;
          if (item.source_id !== selectedSource.id || item.timestamp_ms < runStartedMs) {
            return;
          }
          setDescriptions((prev) => {
            if (prev.some((p) => p.id === item.id)) return prev;
            return [item, ...prev].slice(0, NARRATION_HISTORY);
          });
        }
      } catch {
        // Ignore malformed non-JSON messages
      }
    };
    return () => {
      ws.close();
    };
  }, [selectedSource?.id, runStartedMs]);

  // Annotated video stream WebSocket -> HTML5 Canvas
  useEffect(() => {
    if (!selectedSource || selectedSource.state !== "connected") {
      setLatestHeader(null);
      return;
    }

    setLatestHeader(null);
    let cancelled = false;
    const ws = new WebSocket(buildStreamWsUrl(selectedSource.id));
    ws.binaryType = "arraybuffer";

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
      setEvents([]);
      setLatestHeader(null);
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
            <span className="mb-1.5 block text-xs font-medium text-muted-foreground">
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
                    "h-9 rounded-lg border px-3 text-xs font-medium transition-colors cursor-pointer",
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
              className="mb-1.5 block text-xs font-medium text-muted-foreground"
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
              className="mb-1.5 block text-xs font-medium text-muted-foreground"
            >
              Name
            </label>
            <input
              id="other-source-name"
              type="text"
              value={otherName}
              onChange={(e) => setOtherName(e.target.value)}
              placeholder={otherKind === "file" ? "Test Video" : "Front Gate"}
              className="h-9 w-full rounded-lg border border-border bg-surface-input px-3 text-xs text-foreground placeholder:text-muted-foreground focus:border-brand-accent focus:outline-none"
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

  // Empty State
  if (!selectedSource) {
    return (
      <>
        <div className="my-auto flex flex-1 w-full flex-col items-center justify-center px-6 py-8">
          <h1 className="text-center font-heading text-4xl font-semibold tracking-tight text-foreground sm:text-5xl">
            What are we watching today?
          </h1>

          <p className="mt-3 text-center text-sm text-muted-foreground">
            Live detection, tracking, and scene narration.
          </p>

          {error && (
            <div className="mt-5 w-full max-w-xl">
              <ErrorBanner message={error} onDismiss={() => setError(null)} />
            </div>
          )}

          <div className="mt-8 flex w-full max-w-xl flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-5 py-4 shadow-sm">
            <button
              type="button"
              onClick={openAddOtherSourceModal}
              className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline cursor-pointer"
            >
              Add other source
            </button>
            <Button
              onClick={handleStartWebcam}
              disabled={busySourceId === "__webcam__"}
            >
              {busySourceId === "__webcam__" ? "Starting webcam..." : "Start webcam"}
            </Button>
          </div>
        </div>
        {addSourceModal}
      </>
    );
  }

  const isLiveConnected = selectedSource.state === "connected";

  // Active Live Stream Workspace
  return (
    <>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-6 pt-0 pb-4 lg:[@media(min-height:720px)]:max-h-[calc(100vh-2.75rem)] lg:[@media(min-height:720px)]:min-h-0">
        <div className="flex shrink-0 flex-wrap items-end justify-between gap-4 border-b border-border/60 pb-3">
          <div>
            <h1 className="font-heading text-2xl font-bold tracking-tight text-foreground">
              Live Monitor
            </h1>
            <p className="mt-0.5 text-sm text-muted-foreground">
              Live video feed and current events.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {isLiveConnected ? (
              <Button
                variant="secondary"
                onClick={handleStopSelected}
                disabled={busySourceId === selectedSource.id}
              >
                Stop
              </Button>
            ) : (
              <Button
                onClick={handleStartWebcam}
                disabled={busySourceId === "__webcam__"}
              >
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

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:[@media(min-height:720px)]:min-h-0 lg:[@media(min-height:720px)]:flex-1 lg:[@media(min-height:720px)]:grid-rows-[minmax(0,1fr)]">
          {/* Left 8 Columns: Live Video Canvas + VLM Scene Narration */}
          <div className="flex flex-col gap-3 lg:col-span-8 lg:[@media(min-height:720px)]:min-h-0">
            <Card className="flex shrink-0 flex-col overflow-hidden p-4 lg:[@media(min-height:720px)]:min-h-0 lg:[@media(min-height:720px)]:shrink">
              <div className="mb-3 flex shrink-0 flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className={[
                      "size-2 rounded-full",
                      isLiveConnected
                        ? "bg-[var(--status-success)]"
                        : selectedSource.state === "error"
                          ? "bg-destructive"
                          : "bg-muted-foreground",
                    ].join(" ")}
                  />
                  <span className="text-xs font-medium text-foreground">
                    {formatSourceStatusLabel(selectedSource.state)}
                  </span>
                  <span className="text-muted-foreground" aria-hidden="true">·</span>
                  <span className="text-xs text-muted-foreground">
                    {selectedSource.name}
                  </span>
                </div>
              </div>

              <div className="relative flex h-[46vh] min-h-[240px] max-h-[46vh] w-full shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border bg-page-bg lg:[@media(min-height:720px)]:shrink">
                {!isLiveConnected ? (
                  <div className="max-w-md px-6 text-center">
                    <p className="text-sm font-medium text-muted-foreground">
                      {selectedSource.state === "error"
                        ? selectedSource.last_error
                          ? selectedSource.kind === "webcam"
                            ? formatWebcamError(selectedSource.last_error)
                            : selectedSource.last_error
                          : "Could not open feed"
                        : formatSourceStatusLabel(selectedSource.state)}
                    </p>
                  </div>
                ) : (
                  <canvas ref={canvasRef} className="max-h-full max-w-full object-contain" />
                )}
              </div>

              {/* Plain telemetry row directly inside video card */}
              <div className="mt-3 grid shrink-0 grid-cols-2 gap-4 border-t border-border/60 pt-3 sm:grid-cols-4">
                {[
                  {
                    label: "Capture FPS",
                    value: isLiveConnected
                      ? (latestHeader?.capture_fps ?? selectedSource.capture_fps).toFixed(1)
                      : "–",
                  },
                  {
                    label: "Detection FPS",
                    value: isLiveConnected
                      ? (latestHeader?.detection_fps ?? selectedSource.detection_fps).toFixed(1)
                      : "–",
                  },
                  {
                    label: "Active tracks",
                    value: isLiveConnected
                      ? (latestHeader?.active_tracks ?? selectedSource.active_tracks)
                      : "–",
                  },
                  {
                    label: "Dropped frames",
                    value: isLiveConnected
                      ? (latestHeader?.dropped_frames ?? selectedSource.dropped_frames)
                      : "–",
                  },
                ].map((stat) => (
                  <div key={stat.label}>
                    <div className="text-xs text-muted-foreground">{stat.label}</div>
                    <div className="mt-0.5 font-mono text-sm font-semibold text-foreground">
                      {stat.value}
                    </div>
                  </div>
                ))}
              </div>
            </Card>

          {/* AI Scene Description Panel */}
          <Card className="shrink-0 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2.5">
              <h2 className="text-sm font-semibold text-foreground">
                Scene narration
              </h2>
              <span
                title={descriptions[0]?.disclaimer ?? "AI-generated description; may be inaccurate."}
                className="text-xs text-muted-foreground"
              >
                AI-generated
              </span>
            </div>

            {descriptions.length > 0 ? (
              <div className="sidebar-scrollbar mt-2 min-h-0 max-h-[120px] divide-y divide-border/50 overflow-y-auto pr-1">
                {descriptions.slice(0, NARRATION_HISTORY).map((item) => (
                  <div
                    key={item.id}
                    className="flex items-baseline justify-between gap-3 py-1.5 first:pt-0 last:pb-0"
                  >
                    <p className="min-w-0 flex-1 text-sm leading-snug text-foreground">
                      {firstSentence(item.summary)}
                    </p>
                    <span
                      title={`${item.provider} / ${item.model} · Latency: ${item.latency_ms} ms`}
                      className="shrink-0 font-mono text-[11px] text-muted-foreground"
                    >
                      {formatDescriptionAge(item.timestamp_ms, nowMs)}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-xs text-muted-foreground">
                Waiting for scene description...
              </p>
            )}
          </Card>
        </div>

        {/* Right 4 Columns: Current-Run Live Event Timeline */}
        <div className="lg:col-span-4 lg:[@media(min-height:720px)]:relative">
          <Card className="flex h-[520px] flex-col p-4 lg:[@media(min-height:720px)]:absolute lg:[@media(min-height:720px)]:inset-0 lg:[@media(min-height:720px)]:h-auto">
            <div className="flex items-center justify-between border-b border-border/60 pb-3">
              <h2 className="text-sm font-semibold text-foreground">
                Live Event Timeline
              </h2>
              <span className="font-mono text-xs text-muted-foreground">
                {events.length}
              </span>
            </div>

            <div className="sidebar-scrollbar mt-3 min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
              {events.length === 0 ? (
                <div className="py-8 text-center text-xs text-muted-foreground">
                  No events yet
                </div>
              ) : (
                events.map((ev) => (
                  <div
                    key={ev.id}
                    className="rounded-lg border border-border bg-surface p-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-xs font-medium text-foreground">
                        {formatPlainEventTitle(ev)}
                      </p>
                      <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                        {new Date(ev.timestamp_ms).toLocaleTimeString()}
                      </span>
                    </div>
                    {ev.evidence_url && (
                      <img
                        src={ev.evidence_url}
                        alt={formatPlainEventTitle(ev)}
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
