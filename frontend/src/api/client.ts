import type { HealthInfo, SourceCreatePayload, SourceItem } from "../types/api";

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

export function buildStreamWsUrl(sourceId: string): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/sources/${encodeURIComponent(sourceId)}/stream`;
}

export function buildMjpegUrl(sourceId: string): string {
  return `/api/sources/${encodeURIComponent(sourceId)}/stream.mjpg`;
}

export function buildSnapshotUrl(sourceId: string): string {
  return `/api/sources/${encodeURIComponent(sourceId)}/snapshot?t=${Date.now()}`;
}
