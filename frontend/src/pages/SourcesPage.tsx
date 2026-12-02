import React, { useMemo, useState } from "react";
import {
  ArrowLeft,
  Camera,
  Edit3,
  Play,
  Plus,
  Square,
  Trash2,
  Video,
} from "lucide-react";
import {
  createSource,
  deleteSource,
  maskUriPassword,
  startSource,
  stopSource,
  updateSource,
} from "../api/client";
import type { HealthInfo, SourceCreatePayload, SourceItem, SourceKind } from "../types/api";
import {
  Badge,
  Button,
  Card,
  EmptyStateCard,
  ErrorBanner,
} from "../components/ui/Primitives";

interface SourcesPageProps {
  sources: SourceItem[];
  onSourcesUpdated: () => Promise<void>;
  onSelectSource: (sourceId: string) => void;
  onNavigate: (route: string) => void;
  health: HealthInfo | null;
}

type UiSourceMode = "webcam" | "rtsp" | "web" | "file";

function toBackendKind(mode: UiSourceMode): SourceKind {
  return mode === "web" ? "rtsp" : mode;
}

function inferModeFromSource(src: SourceItem): UiSourceMode {
  if (src.kind === "rtsp" && /^https?:\/\//i.test(src.uri)) {
    return "web";
  }
  return src.kind;
}

export const SourcesPage: React.FC<SourcesPageProps> = ({
  sources,
  onSourcesUpdated,
  onSelectSource,
  onNavigate,
}) => {
  const [name, setName] = useState("Webcam");
  const [sourceMode, setSourceMode] = useState<UiSourceMode>("webcam");
  const [uri, setUri] = useState("0");
  const [frameSkip, setFrameSkip] = useState(1);
  const [targetFps, setTargetFps] = useState<string>("");
  const [loopFile, setLoopFile] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const visibleSources = useMemo(() => {
    const rank = (s: SourceItem) =>
      s.state === "connected" ? 2 : s.state === "connecting" || s.state === "reconnecting" ? 1 : 0;
    const byKey = new Map<string, SourceItem>();
    for (const src of sources) {
      const key = `${src.kind}::${src.uri.trim()}`;
      const prev = byKey.get(key);
      if (!prev || rank(src) > rank(prev)) {
        byKey.set(key, src);
      }
    }
    return Array.from(byKey.values());
  }, [sources]);

  const resetForm = () => {
    setEditingId(null);
    setName("Webcam");
    setSourceMode("webcam");
    setUri("0");
    setFrameSkip(1);
    setTargetFps("");
    setLoopFile(false);
  };

  const handleModeChange = (next: UiSourceMode) => {
    setSourceMode(next);
    if (next === "webcam") {
      if (!editingId && (name === "IP Camera" || name === "Web Stream" || name === "Video File")) {
        setName("Webcam");
      }
      setUri("0");
      setLoopFile(false);
    } else if (next === "rtsp") {
      if (!editingId && name === "Webcam") setName("IP Camera");
      setUri("rtsp://user:password@192.168.1.10:554/stream1");
      setLoopFile(false);
    } else if (next === "web") {
      if (!editingId && name === "Webcam") setName("Web Stream");
      setUri("https://");
      setLoopFile(false);
    } else {
      if (!editingId && name === "Webcam") setName("Video File");
      setUri("");
      setLoopFile(true);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const backendKind = toBackendKind(sourceMode);
      const payload: SourceCreatePayload = {
        name: name.trim(),
        kind: backendKind,
        uri: uri.trim(),
        enabled: true,
        frame_skip: Number(frameSkip) || 1,
        target_fps: targetFps.trim() ? Number(targetFps) : null,
        loop_file: backendKind === "file" ? loopFile : false,
      };
      if (editingId) {
        await updateSource(editingId, payload);
      } else {
        const created = await createSource(payload);
        onSelectSource(created.id);
      }
      resetForm();
      await onSourcesUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save source");
    } finally {
      setBusy(false);
    }
  };

  const handleEdit = (src: SourceItem) => {
    setEditingId(src.id);
    setName(src.name);
    setSourceMode(inferModeFromSource(src));
    setUri(src.uri);
    setFrameSkip(src.frame_skip);
    setTargetFps(src.target_fps ? String(src.target_fps) : "");
    setLoopFile(src.loop_file);
  };

  const handleToggleStartStop = async (src: SourceItem) => {
    setError(null);
    setBusy(true);
    try {
      if (src.state === "connected") {
        await stopSource(src.id);
      } else {
        await startSource(src.id);
        onSelectSource(src.id);
      }
      await onSourcesUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to toggle stream");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (sourceId: string) => {
    setError(null);
    setBusy(true);
    try {
      await deleteSource(sourceId);
      if (editingId === sourceId) resetForm();
      await onSourcesUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete source");
    } finally {
      setBusy(false);
    }
  };

  const uriLabel =
    sourceMode === "webcam"
      ? "Camera Index"
      : sourceMode === "rtsp"
        ? "IP camera / RTSP URL"
        : sourceMode === "web"
          ? "Web stream URL"
          : "Video file path";

  const uriPlaceholder =
    sourceMode === "webcam"
      ? "0"
      : sourceMode === "rtsp"
        ? "rtsp://user:password@192.168.1.10:554/stream1"
        : sourceMode === "web"
          ? "https://example.com/live/stream.m3u8"
          : "C:\\Videos\\camera-clip.mp4";

  return (
    <div className="mx-auto min-h-screen max-w-4xl space-y-6 px-4 py-12 md:py-16">
      <div className="flex items-center justify-between gap-3 border-b border-border/40 pb-4">
        <a
          href="/"
          onClick={(e) => {
            e.preventDefault();
            onNavigate("/");
          }}
          className="inline-flex items-center gap-1.5 font-mono text-xs text-muted-foreground transition-colors hover:text-foreground cursor-pointer"
        >
          <ArrowLeft className="size-3.5" />
          Back to Live Monitor
        </a>
        <div className="flex items-center gap-3">
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              onNavigate("/");
            }}
            className="inline-flex h-7 items-center rounded-lg border border-border bg-card px-2.5 font-mono text-xs font-medium text-foreground transition-colors hover:bg-muted"
          >
            Live View
          </a>
          <span className="font-mono text-xs text-muted-foreground">
            {sources.length} {sources.length === 1 ? "source" : "sources"}
          </span>
        </div>
      </div>

      <div className="space-y-1">
        <h1 className="font-heading text-2xl md:text-3xl font-bold tracking-tight text-foreground">
          Video Sources
        </h1>
        <p className="text-sm text-muted-foreground">
          Connect a webcam, video file, IP camera / RTSP feed, or web stream URL. Passwords stay masked in all views.
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="p-5 lg:col-span-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-foreground">
              {editingId ? "Edit Source" : "Connect Video Source"}
            </h2>
            {editingId && (
              <Button variant="ghost" size="sm" onClick={resetForm}>
                Cancel Edit
              </Button>
            )}
          </div>

          <form onSubmit={handleSubmit} className="space-y-3.5">
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Display Name
              </label>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 text-sm text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                  Source Type
                </label>
                <select
                  value={sourceMode}
                  onChange={(e) => handleModeChange(e.target.value as UiSourceMode)}
                  className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-2.5 text-sm text-foreground focus:border-brand-accent focus:outline-none"
                >
                  <option value="webcam">Local webcam</option>
                  <option value="rtsp">IP camera / RTSP</option>
                  <option value="web">Web stream URL</option>
                  <option value="file">Video file</option>
                </select>
              </div>

              <div>
                <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                  Frame Skip
                </label>
                <input
                  type="number"
                  min={1}
                  max={30}
                  value={frameSkip}
                  onChange={(e) => setFrameSkip(Number(e.target.value))}
                  className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-sm text-foreground focus:border-brand-accent focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                {uriLabel}
              </label>
              <input
                type="text"
                required
                value={uri}
                onChange={(e) => setUri(e.target.value)}
                placeholder={uriPlaceholder}
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-2 items-center gap-3">
              <div>
                <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                  Target FPS (Optional)
                </label>
                <input
                  type="number"
                  min={1}
                  max={60}
                  step="1"
                  value={targetFps}
                  onChange={(e) => setTargetFps(e.target.value)}
                  placeholder="Native"
                  className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:border-brand-accent focus:outline-none"
                />
              </div>
              {sourceMode === "file" && (
                <label className="mt-5 flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={loopFile}
                    onChange={(e) => setLoopFile(e.target.checked)}
                    className="size-4 accent-brand-accent"
                  />
                  Loop video file
                </label>
              )}
            </div>

            <div className="flex flex-wrap gap-2 pt-2">
              <Button type="submit" disabled={busy}>
                <Plus className="size-3.5" />
                {editingId ? "Save Changes" : "Create Source"}
              </Button>
            </div>
          </form>
        </Card>

        <div className="space-y-3 lg:col-span-7">
          {visibleSources.length === 0 ? (
            <EmptyStateCard
              icon={<Camera className="size-5" />}
              title="No sources registered"
              description="Use the form on the left to connect your webcam, video file, IP camera / RTSP feed, or web stream URL."
            />
          ) : (
            visibleSources.map((src) => {
              const isLive = src.state === "connected";
              const isErr = src.state === "error";
              return (
                <Card key={src.id} data-source-id={src.id} interactive className="p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Video className="size-4 text-rust dark:text-brand-accent" />
                        <h3 className="text-sm font-semibold text-foreground">
                          {src.name}
                        </h3>
                        <Badge tone={isLive ? "success" : isErr ? "destructive" : "surface"}>
                          {src.state.toUpperCase()}
                        </Badge>
                        <Badge tone="outline">{src.kind.toUpperCase()}</Badge>
                      </div>

                      <p className="mt-1.5 break-all font-mono text-xs text-muted-foreground">
                        {maskUriPassword(src.uri)}
                      </p>

                      <div className="mt-2 flex flex-wrap gap-3 font-mono text-[11px] text-muted-foreground">
                        <span>Skip: {src.frame_skip}</span>
                        <span>Cap: {src.capture_fps.toFixed(1)} fps</span>
                        <span>Det: {src.detection_fps.toFixed(1)} fps</span>
                        <span className="text-rust dark:text-brand-accent">
                          Tracks: {src.active_tracks}
                        </span>
                      </div>
                      {src.kind === "webcam" &&
                        (src.driver_fps != null ||
                          src.driver_fourcc != null ||
                          src.driver_exposure != null ||
                          src.driver_auto_exposure != null) && (
                          <div className="mt-1 flex flex-wrap gap-3 font-mono text-[10px] text-muted-foreground">
                            <span>Driver FPS: {src.driver_fps ?? "—"}</span>
                            <span>FOURCC: {src.driver_fourcc ?? "—"}</span>
                            <span>Exp: {src.driver_exposure ?? "—"}</span>
                            <span>AutoExp: {src.driver_auto_exposure ?? "—"}</span>
                          </div>
                        )}
                      {src.last_error && (
                        <p className="mt-1.5 font-mono text-[11px] text-destructive">
                          Last notice: {maskUriPassword(src.last_error)}
                        </p>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <Button
                        size="sm"
                        variant={isLive ? "secondary" : "primary"}
                        disabled={busy}
                        onClick={() => handleToggleStartStop(src)}
                      >
                        {isLive ? (
                          <>
                            <Square className="size-3" /> Stop
                          </>
                        ) : (
                          <>
                            <Play className="size-3" /> Start
                          </>
                        )}
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          onSelectSource(src.id);
                          onNavigate("/");
                        }}
                      >
                        View
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          onSelectSource(src.id);
                          onNavigate(`/modules?source=${encodeURIComponent(src.id)}`);
                        }}
                      >
                        Modules
                      </Button>
                      <Button
                        size="icon"
                        variant="ghost"
                        title="Edit source"
                        onClick={() => handleEdit(src)}
                      >
                        <Edit3 className="size-3.5" />
                      </Button>
                      <Button
                        size="icon"
                        variant="ghost"
                        title="Delete source"
                        disabled={busy}
                        onClick={() => handleDelete(src.id)}
                      >
                        <Trash2 className="size-3.5" />
                      </Button>
                    </div>
                  </div>
                </Card>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
