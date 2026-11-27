/** TypeScript API and WebSocket payload contracts (Milestone A). */

export type SourceKind = "webcam" | "rtsp" | "file";

export type SourceState =
  | "idle"
  | "connecting"
  | "connected"
  | "reconnecting"
  | "offline"
  | "stopped"
  | "error";

export interface HealthInfo {
  status: string;
  device: string;
  device_name: string;
  cuda_available: boolean;
  fp16_enabled: boolean;
  yolo_model: string;
  torch_version: string;
  active_sources: number;
  total_sources: number;
  extra: {
    sample_test_video_exists?: boolean;
    sample_test_video_path?: string;
    [key: string]: unknown;
  };
}

export interface SourceItem {
  id: string;
  name: string;
  kind: SourceKind;
  uri: string;
  enabled: boolean;
  frame_skip: number;
  target_fps: number | null;
  loop_file: boolean;
  state: SourceState;
  capture_fps: number;
  detection_fps: number;
  width: number | null;
  height: number | null;
  active_tracks: number;
  dropped_frames: number;
  reconnect_attempts: number;
  last_error: string | null;
}

export interface SourceCreatePayload {
  name: string;
  kind: SourceKind;
  uri: string;
  enabled?: boolean;
  frame_skip?: number;
  target_fps?: number | null;
  loop_file?: boolean;
}

export interface StreamDetection {
  track_id: number;
  class_name: string;
  confidence: number;
  bbox: [number, number, number, number];
}

export interface StreamFrameHeader {
  frame_id: number;
  captured_wall_time_ms: number;
  processed_wall_time_ms: number;
  capture_fps: number;
  detection_fps: number;
  dropped_frames: number;
  stream_skipped_frames: number;
  active_tracks: number;
  width: number;
  height: number;
  detections: StreamDetection[];
}
