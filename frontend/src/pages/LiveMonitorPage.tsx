import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  createSource,
  deleteSource,
  fetchHealth,
  fetchSources,
  startSource,
  stopSource,
} from "../api/client";
import { LiveVideoViewer } from "../components/monitor/LiveVideoViewer";
import type { HealthInfo, SourceItem, SourceKind } from "../types/api";

export function LiveMonitorPage() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("Test Video");
  const [kind, setKind] = useState<SourceKind>("file");
  const [uri, setUri] = useState("data/sample_videos/test.mp4");
  const [frameSkip, setFrameSkip] = useState(1);
  const [loopFile, setLoopFile] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [h, s] = await Promise.all([fetchHealth(), fetchSources()]);
      setHealth(h);
      setSources(s);
      setSelectedId((prev) => {
        if (prev && s.some((item) => item.id === prev)) return prev;
        return s.length > 0 ? s[0].id : null;
      });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reach backend");
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => {
      void refresh();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const handleAddSource = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const created = await createSource({
        name: name.trim() || "Source",
        kind,
        uri: uri.trim(),
        enabled: true,
        frame_skip: frameSkip,
        loop_file: loopFile,
      });
      setSelectedId(created.id);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create source");
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleRun = async (item: SourceItem) => {
    setError(null);
    try {
      if (item.enabled && item.state !== "stopped") {
        await stopSource(item.id);
      } else {
        await startSource(item.id);
      }
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Source action failed");
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await deleteSource(id);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  const selectedSource = sources.find((s) => s.id === selectedId) ?? null;

  return (
    <div className="mx-auto max-w-7xl space-y-4 p-4">
      <header className="flex flex-wrap items-center justify-between gap-3 rounded border border-neutral-300 bg-white px-4 py-3">
        <div>
          <h1 className="text-lg font-semibold text-neutral-900">
            GodsEyE — Milestone A (Capture + Detection Overlay)
          </h1>
          <p className="text-xs text-neutral-500">
            Minimal neutral viewer · WebSocket stream with MJPEG fallback
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {health ? (
            <>
              <span className="rounded border border-neutral-300 bg-neutral-50 px-2.5 py-1 text-neutral-800">
                Device: {health.device_name} ({health.device}
                {health.fp16_enabled ? ", FP16" : ", FP32"})
              </span>
              <span className="rounded border border-neutral-300 bg-neutral-50 px-2.5 py-1 text-neutral-800">
                Model: {health.yolo_model}
              </span>
              <span className="rounded border border-neutral-300 bg-neutral-50 px-2.5 py-1 text-neutral-800">
                Active: {health.active_sources}/{health.total_sources}
              </span>
            </>
          ) : (
            <span className="rounded border border-neutral-300 bg-neutral-100 px-2.5 py-1 text-neutral-600">
              Connecting to backend…
            </span>
          )}
        </div>
      </header>

      {error && (
        <div className="rounded border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-800">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <aside className="space-y-4">
          <form
            onSubmit={handleAddSource}
            className="space-y-3 rounded border border-neutral-300 bg-white p-4 text-xs"
          >
            <h2 className="text-sm font-semibold text-neutral-900">Add Video Source</h2>

            <div className="space-y-1">
              <label className="block font-medium text-neutral-700">Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded border border-neutral-300 px-2.5 py-1.5 text-neutral-900"
                required
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <label className="block font-medium text-neutral-700">Kind</label>
                <select
                  value={kind}
                  onChange={(e) => {
                    const nextKind = e.target.value as SourceKind;
                    setKind(nextKind);
                    if (nextKind === "webcam") {
                      setUri("0");
                      setName("Webcam 0");
                    } else if (nextKind === "file") {
                      setUri("data/sample_videos/test.mp4");
                      setName("Test Video");
                    } else {
                      setUri("rtsp://127.0.0.1:8554/stream");
                      setName("RTSP Stream");
                    }
                  }}
                  className="w-full rounded border border-neutral-300 bg-white px-2 py-1.5 text-neutral-900"
                >
                  <option value="file">File</option>
                  <option value="webcam">Webcam</option>
                  <option value="rtsp">RTSP</option>
                </select>
              </div>

              <div className="space-y-1">
                <label className="block font-medium text-neutral-700">Frame Skip</label>
                <input
                  type="number"
                  min={1}
                  max={30}
                  value={frameSkip}
                  onChange={(e) => setFrameSkip(Math.max(1, Number(e.target.value) || 1))}
                  className="w-full rounded border border-neutral-300 px-2.5 py-1.5 text-neutral-900"
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="block font-medium text-neutral-700">
                {kind === "webcam" ? "Device Index" : kind === "rtsp" ? "RTSP URL" : "File Path"}
              </label>
              <input
                type="text"
                value={uri}
                onChange={(e) => setUri(e.target.value)}
                className="w-full rounded border border-neutral-300 px-2.5 py-1.5 font-mono text-neutral-900"
                required
              />
            </div>

            {kind === "file" && (
              <label className="flex items-center gap-2 text-neutral-700">
                <input
                  type="checkbox"
                  checked={loopFile}
                  onChange={(e) => setLoopFile(e.target.checked)}
                />
                Loop video file at EOF
              </label>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded bg-neutral-900 px-3 py-2 font-medium text-white hover:bg-neutral-700 disabled:opacity-50"
            >
              {submitting ? "Adding…" : "Add & Start Source"}
            </button>
          </form>

          <div className="space-y-2 rounded border border-neutral-300 bg-white p-4">
            <h2 className="text-sm font-semibold text-neutral-900">Sources</h2>
            {sources.length === 0 ? (
              <p className="text-xs text-neutral-500">No sources registered yet.</p>
            ) : (
              <ul className="space-y-2">
                {sources.map((src) => (
                  <li
                    key={src.id}
                    className={`rounded border p-2.5 text-xs ${
                      src.id === selectedId
                        ? "border-neutral-900 bg-neutral-50"
                        : "border-neutral-200 bg-white"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => setSelectedId(src.id)}
                        className="text-left font-semibold text-neutral-900 hover:underline"
                      >
                        {src.name}
                      </button>
                      <span className="rounded bg-neutral-200 px-1.5 py-0.5 text-[11px] text-neutral-700">
                        {src.state}
                      </span>
                    </div>
                    <div className="mt-1 truncate font-mono text-[11px] text-neutral-500">
                      {src.kind}: {src.uri}
                    </div>
                    <div className="mt-1 text-[11px] text-neutral-600">
                      FPS {src.capture_fps.toFixed(1)} · Det {src.detection_fps.toFixed(1)} · Tracks{" "}
                      {src.active_tracks}
                    </div>
                    {src.last_error && (
                      <div className="mt-1 text-[11px] text-red-700">{src.last_error}</div>
                    )}
                    <div className="mt-2 flex gap-2">
                      <button
                        type="button"
                        onClick={() => void handleToggleRun(src)}
                        className="rounded border border-neutral-300 bg-white px-2 py-1 text-[11px] font-medium hover:bg-neutral-100"
                      >
                        {src.enabled && src.state !== "stopped" ? "Stop" : "Start"}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(src.id)}
                        className="rounded border border-neutral-300 bg-white px-2 py-1 text-[11px] text-red-700 hover:bg-red-50"
                      >
                        Remove
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </aside>

        <main className="lg:col-span-2">
          <LiveVideoViewer source={selectedSource} />
        </main>
      </div>
    </div>
  );
}
