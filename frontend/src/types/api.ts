/** TypeScript API and WebSocket payload contracts for GodsEyE. */

export type SourceKind = "webcam" | "rtsp" | "file";

export type SourceErrorCode =
  | "auth_failed"
  | "stream_not_found"
  | "connection_refused"
  | "host_unreachable"
  | "timeout"
  | "decode_failed"
  | "unknown";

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
  vlm_status?: string;
  vlm_provider?: string;
  vlm_model?: string;
  vlm_detail?: string;
  vlm_key_configured?: boolean;
  vlm_last_ok_at?: string | null;
  vlm_last_error?: string | null;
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
  last_error_code?: SourceErrorCode | null;
  driver_fps?: number | null;
  driver_fourcc?: string | null;
  driver_exposure?: number | null;
  driver_auto_exposure?: number | null;
  started_at?: string | null;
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

export interface EventItem {
  id: string;
  source_id: string;
  module_id: string;
  event_type: string;
  label: string;
  confidence: number;
  track_id: number | null;
  object_class: string | null;
  metadata: Record<string, unknown>;
  evidence_path: string | null;
  evidence_url: string | null;
  evidence_kind: "frame" | "clip" | "none";
  is_ai_generated: boolean;
  timestamp_utc: string;
  timestamp_ms: number;
}

export interface DescriptionItem {
  id: string;
  source_id: string;
  summary: string;
  provider: string;
  model: string;
  confidence: number | null;
  detector_context: Record<string, unknown>;
  thumbnail_path: string | null;
  thumbnail_url: string | null;
  is_ai_generated: true;
  disclaimer: string;
  latency_ms: number;
  timestamp_utc: string;
  timestamp_ms: number;
}

export interface FeedEnvelope {
  kind: "event" | "description" | "source_status";
  payload: Record<string, unknown>;
}

export interface AppSettingsView {
  vlm_provider: "gemini" | "claude" | "qwen_local";
  vlm_interval_sec: number;
  gemini_model: string;
  gemini_api_key_configured: boolean;
  anthropic_model: string;
  anthropic_api_key_configured: boolean;
  qwen_base_url: string;
  qwen_model: string;
  stationary_seconds: number;
  yolo_conf: number;
  default_frame_skip: number;
  retention_days: number;
  max_storage_mb: number;
  storage_bytes: number;
}

export type AppSettingsUpdate = Partial<
  Pick<
    AppSettingsView,
    | "vlm_provider"
    | "vlm_interval_sec"
    | "qwen_base_url"
    | "qwen_model"
    | "stationary_seconds"
    | "yolo_conf"
    | "default_frame_skip"
    | "retention_days"
    | "max_storage_mb"
  >
>;

export type TriggerActionType = "log_only" | "webhook" | "mqtt" | "telegram" | "push";

export interface TriggerRuleItem {
  id: string;
  name: string;
  source_id: string | null;
  event_type: string;
  min_confidence: number;
  action_type: TriggerActionType;
  action_config: Record<string, unknown>;
  enabled: boolean;
  dry_run: true;
  created_at: string;
}

export interface TriggerRuleCreate {
  name: string;
  source_id?: string | null;
  event_type: string;
  min_confidence: number;
  action_type: TriggerActionType;
  action_config?: Record<string, unknown>;
  enabled?: boolean;
}

export interface SourceModuleState {
  source_id: string;
  module_id: string;
  enabled: boolean;
  config: Record<string, unknown>;
  updated_at: string;
}

export interface ModuleDescriptor {
  module_id: string;
  name: string;
  description: string;
  event_types: string[];
  config_schema: Record<string, unknown>;
  default_config: Record<string, unknown>;
  source_configs: SourceModuleState[];
}

export interface ChatCitation {
  id: string;
  timestamp: string;
  type: string;
  text: string;
  thumbnail_url: string | null;
}

export interface ChatAskRequest {
  question: string;
  source_id?: string | null;
  from_ts?: string | number | null;
  to_ts?: string | number | null;
}

export interface ChatAskResponse {
  answer: string;
  citations: ChatCitation[];
  is_ai_generated: boolean;
  degraded?: boolean;
  disclaimer: string;
}
