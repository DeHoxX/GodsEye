import React, { useEffect, useState } from "react";
import { Image, Search, Sparkles } from "lucide-react";
import { fetchDescriptions, fetchEvents } from "../api/client";
import type { DescriptionItem, EventItem, SourceItem } from "../types/api";
import {
  AIDisclaimerBadge,
  Badge,
  Button,
  Card,
  EmptyStateCard,
  ErrorBanner,
  SectionEyebrow,
} from "../components/ui/Primitives";

interface EventsSearchPageProps {
  sources: SourceItem[];
}

export const EventsSearchPage: React.FC<EventsSearchPageProps> = ({ sources }) => {
  const [tab, setTab] = useState<"events" | "descriptions">("events");
  const [q, setQ] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [eventType, setEventType] = useState("");
  const [moduleId, setModuleId] = useState("");
  const [minConfidence, setMinConfidence] = useState("");
  const [fromLocal, setFromLocal] = useState("");
  const [toLocal, setToLocal] = useState("");

  const [events, setEvents] = useState<EventItem[]>([]);
  const [descriptions, setDescriptions] = useState<DescriptionItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  const runSearch = async () => {
    setLoading(true);
    setError(null);
    try {
      const fromTs = fromLocal ? new Date(fromLocal).getTime() : undefined;
      const toTs = toLocal ? new Date(toLocal).getTime() : undefined;
      const [evRows, descRows] = await Promise.all([
        fetchEvents({
          q: q || undefined,
          source_id: sourceId || undefined,
          event_type: eventType || undefined,
          module_id: moduleId || undefined,
          min_confidence: minConfidence ? Number(minConfidence) : undefined,
          from_ts_ms: fromTs && !Number.isNaN(fromTs) ? fromTs : undefined,
          to_ts_ms: toTs && !Number.isNaN(toTs) ? toTs : undefined,
          limit: 120,
        }),
        fetchDescriptions({
          q: q || undefined,
          source_id: sourceId || undefined,
          from_ts_ms: fromTs && !Number.isNaN(fromTs) ? fromTs : undefined,
          to_ts_ms: toTs && !Number.isNaN(toTs) ? toTs : undefined,
          limit: 60,
        }),
      ]);
      setEvents(evRows);
      setDescriptions(descRows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to query SQLite FTS5 history");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void runSearch();
  }, []);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void runSearch();
  };

  const sourceNameMap = Object.fromEntries(sources.map((s) => [s.id, s.name]));

  return (
    <div className="space-y-6">
      <div className="border-b border-[var(--border-subtle)] pb-5">
        <SectionEyebrow>SQLite WAL + FTS5 Full-Text Index</SectionEyebrow>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-[var(--text-primary)] sm:text-3xl">
          Events &amp; Search
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Filter detected object lifecycle events, module alerts, and AI scene descriptions with JPEG keyframe evidence.
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      {/* Search & Filters */}
      <Card className="p-4">
        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <div className="relative min-w-[220px] flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-[var(--text-secondary)]" />
              <input
                type="text"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Search FTS5 keywords (e.g. person, bag, zone, wooden floor)..."
                className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pr-3 pl-9 font-mono text-xs text-[var(--text-primary)] focus:border-[var(--accent-lime)] focus:outline-none"
              />
            </div>
            <Button type="submit" disabled={loading}>
              <Search className="size-3.5" />
              {loading ? "Searching..." : "Search"}
            </Button>
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
            <select
              value={sourceId}
              onChange={(e) => setSourceId(e.target.value)}
              className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-xs text-[var(--text-primary)]"
            >
              <option value="">All Sources</option>
              {sources.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>

            <input
              type="text"
              value={eventType}
              onChange={(e) => setEventType(e.target.value)}
              placeholder="Event type..."
              className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)]"
            />

            <select
              value={moduleId}
              onChange={(e) => setModuleId(e.target.value)}
              className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-xs text-[var(--text-primary)]"
            >
              <option value="">All Modules</option>
              <option value="core.event_engine">core.event_engine</option>
              <option value="person_counter">person_counter</option>
              <option value="loitering">loitering</option>
              <option value="zone_intrusion">zone_intrusion</option>
            </select>

            <input
              type="number"
              min={0}
              max={1}
              step="0.05"
              value={minConfidence}
              onChange={(e) => setMinConfidence(e.target.value)}
              placeholder="Min conf (0..1)"
              className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)]"
            />

            <input
              type="datetime-local"
              value={fromLocal}
              onChange={(e) => setFromLocal(e.target.value)}
              title="From date/time"
              className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-[11px] text-[var(--text-primary)]"
            />

            <input
              type="datetime-local"
              value={toLocal}
              onChange={(e) => setToLocal(e.target.value)}
              title="To date/time"
              className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 font-mono text-[11px] text-[var(--text-primary)]"
            />
          </div>
        </form>
      </Card>

      {/* Tabs */}
      <div className="flex items-center gap-2">
        <Button
          variant={tab === "events" ? "primary" : "outline"}
          size="sm"
          onClick={() => setTab("events")}
        >
          Events ({events.length})
        </Button>
        <Button
          variant={tab === "descriptions" ? "primary" : "outline"}
          size="sm"
          onClick={() => setTab("descriptions")}
        >
          <Sparkles className="size-3.5" /> AI Descriptions ({descriptions.length})
        </Button>
      </div>

      {tab === "events" ? (
        events.length === 0 ? (
          <EmptyStateCard
            icon={<Search className="size-5" />}
            title="No matching events found"
            description="Adjust your FTS5 search terms or filters, or stream a video source to record events."
          />
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
            {events.map((ev) => (
              <Card key={ev.id} interactive className="flex flex-col justify-between p-4">
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone={ev.module_id.startsWith("core") ? "surface" : "lime"}>
                      {ev.event_type}
                    </Badge>
                    <span className="font-mono text-[10px] text-[var(--text-secondary)]">
                      {new Date(ev.timestamp_ms).toLocaleString()}
                    </span>
                  </div>
                  <p className="mt-2 text-sm font-semibold text-[var(--text-primary)]">
                    {ev.label}
                  </p>
                  <div className="mt-1.5 flex flex-wrap gap-2 font-mono text-[11px] text-[var(--text-secondary)]">
                    <span>{sourceNameMap[ev.source_id] ?? ev.source_id}</span>
                    <span>·</span>
                    <span>{ev.module_id}</span>
                    <span>·</span>
                    <span className="text-[var(--accent-lime)]">
                      {(ev.confidence * 100).toFixed(0)}%
                    </span>
                  </div>
                </div>

                {ev.evidence_url && (
                  <button
                    type="button"
                    onClick={() => setPreviewUrl(ev.evidence_url)}
                    className="group relative mt-3 overflow-hidden rounded-lg border border-[var(--border-subtle)] cursor-pointer"
                  >
                    <img
                      src={ev.evidence_url}
                      alt={ev.label}
                      className="h-36 w-full object-cover transition-transform duration-200 group-hover:scale-[1.02]"
                    />
                    <span className="absolute right-2 bottom-2 inline-flex items-center gap-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)]/90 px-2 py-0.5 font-mono text-[10px] text-[var(--text-primary)]">
                      <Image className="size-3" /> Keyframe
                    </span>
                  </button>
                )}
              </Card>
            ))}
          </div>
        )
      ) : descriptions.length === 0 ? (
        <EmptyStateCard
          icon={<Sparkles className="size-5" />}
          title="No AI scene descriptions recorded"
          description="Start a video stream with a configured VLM provider to populate searchable natural-language scene history."
        />
      ) : (
        <div className="space-y-3">
          {descriptions.map((desc) => (
            <Card key={desc.id} className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Badge tone="emerald">
                    {desc.provider} / {desc.model}
                  </Badge>
                  <span className="font-mono text-xs text-[var(--text-secondary)]">
                    {sourceNameMap[desc.source_id] ?? desc.source_id} · {desc.latency_ms} ms
                  </span>
                </div>
                <AIDisclaimerBadge text={desc.disclaimer} />
              </div>
              <p className="mt-2.5 text-sm leading-relaxed text-[var(--text-primary)]">
                {desc.summary}
              </p>
              <div className="mt-2 font-mono text-[11px] text-[var(--text-secondary)]">
                {new Date(desc.timestamp_ms).toLocaleString()}
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* Thumbnail Lightbox */}
      {previewUrl && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--bg-canvas)]/90 p-6 backdrop-blur-xs"
          onClick={() => setPreviewUrl(null)}
        >
          <div
            className="max-w-3xl rounded-xl border border-[var(--border-strong)] bg-[var(--bg-panel)] p-3"
            onClick={(e) => e.stopPropagation()}
          >
            <img
              src={previewUrl}
              alt="Event evidence keyframe"
              className="max-h-[75vh] w-auto rounded-lg"
            />
            <div className="mt-3 flex justify-end">
              <Button size="sm" variant="secondary" onClick={() => setPreviewUrl(null)}>
                Close Preview
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
