import type {
  AppSettingsUpdate,
  AppSettingsView,
  ChatAskRequest,
  ChatAskResponse,
  DescriptionItem,
  EventItem,
  HealthInfo,
  ModuleDescriptor,
  SourceCreatePayload,
  SourceItem,
  SourceModuleState,
  TriggerRuleCreate,
  TriggerRuleItem,
} from "../types/api";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Request failed with status ${response.status}`);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function maskUriPassword(uri: string): string {
  // Mask embedded credentials such as rtsp://user:secret@host/stream -> rtsp://user:****@host/stream
  return uri.replace(/([a-zA-Z][a-zA-Z0-9+.-]*:\/\/[^:/\s@]+:)([^@\s]+)(@)/g, "$1****$3");
}

export function fetchHealth(): Promise<HealthInfo> {
  return requestJson<HealthInfo>("/api/health");
}

export function fetchSources(): Promise<SourceItem[]> {
  return requestJson<SourceItem[]>("/api/sources");
}

export function createSource(payload: SourceCreatePayload): Promise<SourceItem> {
  return requestJson<SourceItem>("/api/sources", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateSource(
  sourceId: string,
  payload: Partial<SourceCreatePayload>,
): Promise<SourceItem> {
  return requestJson<SourceItem>(`/api/sources/${encodeURIComponent(sourceId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteSource(sourceId: string): Promise<void> {
  return requestJson<void>(`/api/sources/${encodeURIComponent(sourceId)}`, {
    method: "DELETE",
  });
}

export function startSource(sourceId: string): Promise<SourceItem> {
  return requestJson<SourceItem>(`/api/sources/${encodeURIComponent(sourceId)}/start`, {
    method: "POST",
  });
}

export function stopSource(sourceId: string): Promise<SourceItem> {
  return requestJson<SourceItem>(`/api/sources/${encodeURIComponent(sourceId)}/stop`, {
    method: "POST",
  });
}

export interface EventQueryFilters {
  source_id?: string;
  event_type?: string;
  module_id?: string;
  min_confidence?: number;
  from_ts_ms?: number;
  to_ts_ms?: number;
  q?: string;
  limit?: number;
  offset?: number;
}

export function fetchEvents(filters: EventQueryFilters = {}): Promise<EventItem[]> {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([key, val]) => {
    if (val !== undefined && val !== null && String(val).trim() !== "") {
      params.set(key, String(val));
    }
  });
  const qs = params.toString();
  return requestJson<EventItem[]>(`/api/events${qs ? `?${qs}` : ""}`);
}

export function fetchDescriptions(filters: {
  source_id?: string;
  from_ts_ms?: number;
  to_ts_ms?: number;
  q?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<DescriptionItem[]> {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([key, val]) => {
    if (val !== undefined && val !== null && String(val).trim() !== "") {
      params.set(key, String(val));
    }
  });
  const qs = params.toString();
  return requestJson<DescriptionItem[]>(`/api/descriptions${qs ? `?${qs}` : ""}`);
}

export function fetchSettings(): Promise<AppSettingsView> {
  return requestJson<AppSettingsView>("/api/settings");
}

export function patchSettings(payload: AppSettingsUpdate): Promise<AppSettingsView> {
  return requestJson<AppSettingsView>("/api/settings", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function fetchTriggers(): Promise<TriggerRuleItem[]> {
  return requestJson<TriggerRuleItem[]>("/api/triggers");
}

export function createTrigger(payload: TriggerRuleCreate): Promise<TriggerRuleItem> {
  return requestJson<TriggerRuleItem>("/api/triggers", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteTrigger(triggerId: string): Promise<void> {
  return requestJson<void>(`/api/triggers/${encodeURIComponent(triggerId)}`, {
    method: "DELETE",
  });
}

export function fetchModules(): Promise<ModuleDescriptor[]> {
  return requestJson<ModuleDescriptor[]>("/api/modules");
}

export function updateSourceModule(
  sourceId: string,
  moduleId: string,
  payload: { enabled: boolean; config: Record<string, unknown> },
): Promise<SourceModuleState> {
  return requestJson<SourceModuleState>(
    `/api/sources/${encodeURIComponent(sourceId)}/modules/${encodeURIComponent(moduleId)}`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
    },
  );
}

export function buildStreamWsUrl(sourceId: string): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/sources/${encodeURIComponent(sourceId)}/stream`;
}

export function buildFeedWsUrl(sourceId?: string): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const suffix = sourceId ? `?source_id=${encodeURIComponent(sourceId)}` : "";
  return `${proto}//${window.location.host}/ws/feed${suffix}`;
}

export function buildMjpegUrl(sourceId: string): string {
  return `/api/sources/${encodeURIComponent(sourceId)}/stream.mjpg`;
}

export function buildSnapshotUrl(sourceId: string): string {
  return `/api/sources/${encodeURIComponent(sourceId)}/snapshot?t=${Date.now()}`;
}

export function askVideoChat(payload: ChatAskRequest): Promise<ChatAskResponse> {
  return requestJson<ChatAskResponse>("/api/chat/ask", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
