import React, { useState } from "react";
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
import type { NavRoute } from "../components/shell/Sidebar";

interface SourcesPageProps {
  sources: SourceItem[];
  onSourcesUpdated: () => Promise<void>;
  onSelectSource: (sourceId: string) => void;
  onNavigate: (route: NavRoute) => void;
  health: HealthInfo | null;
}

export const SourcesPage: React.FC<SourcesPageProps> = ({
  sources,
  onSourcesUpdated,
  onSelectSource,
  onNavigate,
  health,
}) => {
  const [name, setName] = useState("Camera 1");
  const [kind, setKind] = useState<SourceKind>("file");
  const [uri, setUri] = useState("data/sample_videos/test.mp4");
  const [frameSkip, setFrameSkip] = useState(1);
  const [targetFps, setTargetFps] = useState<string>("");
  const [loopFile, setLoopFile] = useState(true);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const resetForm = () => {
    setEditingId(null);
    setName("Camera 1");
    setKind("file");
    setUri("data/sample_videos/test.mp4");
    setFrameSkip(1);
    setTargetFps("");
    setLoopFile(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const payload: SourceCreatePayload = {
        name: name.trim(),
        kind,
        uri: uri.trim(),
        enabled: true,
        frame_skip: Number(frameSkip) || 1,
        target_fps: targetFps.trim() ? Number(targetFps) : null,
        loop_file: loopFile,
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
    setKind(src.kind);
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

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-6 py-8 md:py-10">
      <div className="flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={() => onNavigate("/")}
          className="inline-flex items-center gap-1.5 font-mono text-xs text-[var(--text-secondary)] transition-colors hover:text-[var(--text-primary)] cursor-pointer"
        >
          <ArrowLeft className="size-3.5" />
          Back to Live Monitor
        </button>
        <div className="flex items-center gap-3">
          <Button variant="outline" size="sm" onClick={() => onNavigate("/")}>
            Live View
          </Button>
          <span className="font-mono text-xs text-[var(--text-secondary)]">
            {sources.length} {sources.length === 1 ? "source" : "sources"}
          </span>
        </div>
      </div>

      <div className="border-b border-[var(--border-subtle)] pb-4">
        <h1 className="text-2xl font-bold tracking-tight text-[var(--text-primary)]">
          Video Sources
        </h1>
        <p className="mt-1 font-mono text-xs text-[var(--text-secondary)]">
          Manage webcams, RTSP cameras, and local playback streams. Passwords stay masked in all views.
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Source Form */}
        <Card className="p-5 lg:col-span-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">
              {editingId ? "Edit Source" : "Connect New Video Source"}
            </h2>
            {editingId && (
              <Button variant="ghost" size="sm" onClick={resetForm}>
                Cancel Edit
              </Button>
            )}
          </div>

          <form onSubmit={handleSubmit} className="space-y-3.5">
            <div>
              <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                Display Name
              </label>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm text-[var(--text-primary)] focus:border-[var(--accent-bright)] focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                  Kind
                </label>
                <select
                  value={kind}
                  onChange={(e) => {
                    const next = e.target.value as SourceKind;
                    setKind(next);
                    if (next === "webcam") setUri("0");
                    else if (next === "rtsp") setUri("rtsp://user:password@192.168.1.10:554/stream1");
                    else setUri(health?.extra?.sample_test_video_path || "data/sample_videos/test.mp4");
                  }}
                  className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 text-sm text-[var(--text-primary)] focus:border-[var(--accent-bright)] focus:outline-none"
                >
                  <option value="file">Video File</option>
                  <option value="rtsp">RTSP / IP Camera</option>
                  <option value="webcam">Local Webcam</option>
                </select>
              </div>

              <div>
                <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                  Frame Skip
                </label>
                <input
                  type="number"
                  min={1}
                  max={30}
                  value={frameSkip}
                  onChange={(e) => setFrameSkip(Number(e.target.value))}
                  className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 font-mono text-sm text-[var(--text-primary)] focus:border-[var(--accent-bright)] focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                {kind === "webcam" ? "Device Index" : kind === "rtsp" ? "RTSP URL" : "File Path"}
              </label>
              <input
                type={kind === "rtsp" && !editingId ? "text" : "text"}
                required
                value={uri}
                onChange={(e) => setUri(e.target.value)}
                placeholder={kind === "rtsp" ? "rtsp://user:pass@host:554/stream" : "data/sample_videos/test.mp4"}
                className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 font-mono text-xs text-[var(--text-primary)] focus:border-[var(--accent-bright)] focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-2 items-center gap-3">
              <div>
                <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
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
                  className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 font-mono text-xs text-[var(--text-primary)] focus:border-[var(--accent-bright)] focus:outline-none"
                />
              </div>
              <label className="mt-5 flex items-center gap-2 text-xs text-[var(--text-secondary)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={loopFile}
                  onChange={(e) => setLoopFile(e.target.checked)}
                  className="size-4 accent-[var(--accent-primary)]"
                />
                Loop video file
              </label>
            </div>

            <div className="flex flex-wrap gap-2 pt-2">
              <Button type="submit" disabled={busy}>
                <Plus className="size-3.5" />
                {editingId ? "Save Changes" : "Create Source"}
              </Button>
              {health?.extra?.sample_test_video_path && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    setKind("file");
                    setName("Sample Room Feed");
                    setUri(String(health.extra.sample_test_video_path));
                    setLoopFile(true);
                  }}
                >
                  Fill Sample Video
                </Button>
              )}
            </div>
          </form>
        </Card>

        {/* Source List */}
        <div className="space-y-3 lg:col-span-7">
          {sources.length === 0 ? (
            <EmptyStateCard
              icon={<Camera className="size-5" />}
              title="No sources registered"
              description="Use the form on the left to add a video file, webcam, or RTSP stream."
            />
          ) : (
            sources.map((src) => {
              const isLive = src.state === "connected";
              return (
                <Card key={src.id} interactive className="p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Video className="size-4 text-[var(--accent-primary)]" />
                        <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                          {src.name}
                        </h3>
                        <Badge tone={isLive ? "emerald" : "surface"}>
                          {src.state.toUpperCase()}
                        </Badge>
                        <Badge tone="outline">{src.kind.toUpperCase()}</Badge>
                      </div>

                      <p className="mt-1.5 break-all font-mono text-xs text-[var(--text-secondary)]">
                        {maskUriPassword(src.uri)}
                      </p>

                      <div className="mt-2 flex flex-wrap gap-3 font-mono text-[11px] text-[var(--text-secondary)]">
                        <span>Skip: {src.frame_skip}</span>
                        <span>Cap: {src.capture_fps.toFixed(1)} fps</span>
                        <span>Det: {src.detection_fps.toFixed(1)} fps</span>
                        <span className="text-[var(--accent-bright)]">
                          Tracks: {src.active_tracks}
                        </span>
                      </div>
                      {src.last_error && (
                        <p className="mt-1.5 font-mono text-[11px] text-[var(--accent-bright)]">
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
