import { useEffect, useRef, useState } from "react";
import { buildMjpegUrl, buildStreamWsUrl } from "../../api/client";
import type { SourceItem, StreamFrameHeader } from "../../types/api";

interface LiveVideoViewerProps {
  source: SourceItem | null;
}

type TransportMode = "ws" | "mjpeg";

export function LiveVideoViewer({ source }: LiveVideoViewerProps) {
  const [transport, setTransport] = useState<TransportMode>("ws");
  const [wsStatus, setWsStatus] = useState<string>("idle");
  const [frameUrl, setFrameUrl] = useState<string | null>(null);
  const [frameMeta, setFrameMeta] = useState<StreamFrameHeader | null>(null);
  const [wsFallbackNotice, setWsFallbackNotice] = useState<string | null>(null);

  const objectUrlRef = useRef<string | null>(null);

  useEffect(() => {
    return () => {
      if (objectUrlRef.current) {
        URL.revokeObjectURL(objectUrlRef.current);
        objectUrlRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (!source || !source.enabled || transport !== "ws") {
      setWsStatus("idle");
      return;
    }

    let closedByEffect = false;
    let reconnectTimer: number | undefined;
    let consecutiveErrors = 0;
    let ws: WebSocket | null = null;

    const connect = () => {
      if (closedByEffect) return;
      setWsStatus("connecting");
      ws = new WebSocket(buildStreamWsUrl(source.id));
      ws.binaryType = "arraybuffer";

      ws.onopen = () => {
        consecutiveErrors = 0;
        setWsStatus("streaming");
        setWsFallbackNotice(null);
      };

      ws.onmessage = (event) => {
        if (!(event.data instanceof ArrayBuffer)) return;
        const buf = event.data;
        if (buf.byteLength < 4) return;

        const view = new DataView(buf);
        const headerLen = view.getUint32(0, false);
        if (buf.byteLength < 4 + headerLen) return;

        const headerBytes = new Uint8Array(buf, 4, headerLen);
        const headerText = new TextDecoder().decode(headerBytes);
        const meta = JSON.parse(headerText) as StreamFrameHeader;
        const jpegSlice = new Uint8Array(buf, 4 + headerLen);
        const blob = new Blob([jpegSlice], { type: "image/jpeg" });
        const nextUrl = URL.createObjectURL(blob);

        if (objectUrlRef.current) {
          URL.revokeObjectURL(objectUrlRef.current);
        }
        objectUrlRef.current = nextUrl;
        setFrameUrl(nextUrl);
        setFrameMeta(meta);
      };

      ws.onerror = () => {
        consecutiveErrors += 1;
      };

      ws.onclose = () => {
        if (closedByEffect) return;
        if (consecutiveErrors >= 2) {
          setWsFallbackNotice("WebSocket stream failed; switched to MJPEG fallback.");
          setTransport("mjpeg");
          return;
        }
        setWsStatus("reconnecting");
        reconnectTimer = window.setTimeout(connect, 1000);
      };
    };

    connect();

    return () => {
      closedByEffect = true;
      if (reconnectTimer !== undefined) {
        window.clearTimeout(reconnectTimer);
      }
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        ws.close();
      }
    };
  }, [source?.id, source?.enabled, transport]);

  if (!source) {
    return (
      <div className="flex h-96 items-center justify-center rounded border border-neutral-300 bg-white text-sm text-neutral-500">
        Select or add a video source to view the live stream.
      </div>
    );
  }

  return (
    <div className="space-y-3 rounded border border-neutral-300 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 pb-3">
        <div>
          <h2 className="text-base font-semibold text-neutral-900">{source.name}</h2>
          <p className="text-xs text-neutral-500">
            {source.kind.toUpperCase()} · {source.uri} · State: {source.state}
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <span className="rounded bg-neutral-100 px-2 py-1 text-neutral-700">
            Transport: {transport === "ws" ? `WebSocket (${wsStatus})` : "MJPEG fallback"}
          </span>
          <button
            type="button"
            onClick={() => {
              setWsFallbackNotice(null);
              setTransport(transport === "ws" ? "mjpeg" : "ws");
            }}
            className="rounded border border-neutral-300 bg-neutral-50 px-2.5 py-1 font-medium text-neutral-800 hover:bg-neutral-200"
          >
            Switch to {transport === "ws" ? "MJPEG" : "WebSocket"}
          </button>
        </div>
      </div>

      {wsFallbackNotice && (
        <div className="rounded border border-neutral-300 bg-neutral-100 px-3 py-2 text-xs text-neutral-700">
          {wsFallbackNotice}
        </div>
      )}

      <div className="relative flex min-h-80 items-center justify-center overflow-hidden rounded border border-neutral-200 bg-neutral-900">
        {!source.enabled ? (
          <p className="text-sm text-neutral-300">Source is stopped. Click Start to stream.</p>
        ) : transport === "mjpeg" ? (
          <img
            src={buildMjpegUrl(source.id)}
            alt={`${source.name} MJPEG stream`}
            className="max-h-[540px] w-full object-contain"
          />
        ) : frameUrl ? (
          <img
            src={frameUrl}
            alt={`${source.name} WebSocket stream`}
            className="max-h-[540px] w-full object-contain"
          />
        ) : (
          <p className="text-sm text-neutral-300">Waiting for first decoded frame…</p>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-5">
        <div className="rounded border border-neutral-200 bg-neutral-50 p-2">
          <div className="text-neutral-500">Capture FPS</div>
          <div className="font-mono text-sm font-semibold text-neutral-900">
            {(frameMeta?.capture_fps ?? source.capture_fps).toFixed(1)}
          </div>
        </div>
        <div className="rounded border border-neutral-200 bg-neutral-50 p-2">
          <div className="text-neutral-500">Detection FPS</div>
          <div className="font-mono text-sm font-semibold text-neutral-900">
            {(frameMeta?.detection_fps ?? source.detection_fps).toFixed(1)}
          </div>
        </div>
        <div className="rounded border border-neutral-200 bg-neutral-50 p-2">
          <div className="text-neutral-500">Active Tracks</div>
          <div className="font-mono text-sm font-semibold text-neutral-900">
            {frameMeta?.active_tracks ?? source.active_tracks}
          </div>
        </div>
        <div className="rounded border border-neutral-200 bg-neutral-50 p-2">
          <div className="text-neutral-500">Frame #</div>
          <div className="font-mono text-sm font-semibold text-neutral-900">
            {frameMeta?.frame_id ?? "—"}
          </div>
        </div>
        <div className="rounded border border-neutral-200 bg-neutral-50 p-2">
          <div className="text-neutral-500">Dropped (Slot)</div>
          <div className="font-mono text-sm font-semibold text-neutral-900">
            {frameMeta?.dropped_frames ?? source.dropped_frames}
          </div>
        </div>
      </div>

      {frameMeta && frameMeta.detections.length > 0 && (
        <div className="rounded border border-neutral-200 bg-neutral-50 p-2">
          <div className="mb-1 text-xs font-medium text-neutral-600">Current Tracks</div>
          <div className="flex flex-wrap gap-1.5">
            {frameMeta.detections.map((d) => (
              <span
                key={`${d.class_name}-${d.track_id}`}
                className="rounded border border-neutral-300 bg-white px-2 py-0.5 font-mono text-xs text-neutral-800"
              >
                {d.class_name} #{d.track_id} ({(d.confidence * 100).toFixed(0)}%)
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
