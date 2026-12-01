import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowUpRight,
  Image,
  Loader2,
  MessageSquare,
  Search,
  Send,
  Sparkles,
} from "lucide-react";
import { askVideoChat, fetchDescriptions, fetchEvents } from "../api/client";
import type {
  ChatAskResponse,
  ChatCitation,
  DescriptionItem,
  EventItem,
  HealthInfo,
  SourceItem,
} from "../types/api";
import {
  AIDisclaimerBadge,
  Badge,
  Button,
  Card,
  EmptyStateCard,
  ErrorBanner,
} from "../components/ui/Primitives";
import type { NavRoute } from "../components/shell/Sidebar";

interface EventsSearchPageProps {
  sources: SourceItem[];
  health?: HealthInfo | null;
  onNavigate?: (route: NavRoute) => void;
}

type ChatRangePreset = "all" | "5m" | "1h" | "today" | "custom";

export const EventsSearchPage: React.FC<EventsSearchPageProps> = ({
  sources,
  health,
  onNavigate,
}) => {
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

  // Ask-the-video Chat state
  const [chatQuestion, setChatQuestion] = useState("");
  const [chatSourceId, setChatSourceId] = useState("");
  const [chatRange, setChatRange] = useState<ChatRangePreset>("all");
  const [chatFromLocal, setChatFromLocal] = useState("");
  const [chatToLocal, setChatToLocal] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [chatResult, setChatResult] = useState<ChatAskResponse | null>(null);
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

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

  const resolveChatBounds = (): { from_ts?: number; to_ts?: number } => {
    const now = Date.now();
    if (chatRange === "5m") return { from_ts: now - 5 * 60_000, to_ts: now };
    if (chatRange === "1h") return { from_ts: now - 3_600_000, to_ts: now };
    if (chatRange === "today") {
      const start = new Date();
      start.setHours(0, 0, 0, 0);
      return { from_ts: start.getTime(), to_ts: now };
    }
    if (chatRange === "custom") {
      const f = chatFromLocal ? new Date(chatFromLocal).getTime() : undefined;
      const t = chatToLocal ? new Date(chatToLocal).getTime() : undefined;
      return {
        from_ts: f && !Number.isNaN(f) ? f : undefined,
        to_ts: t && !Number.isNaN(t) ? t : undefined,
      };
    }
    return {};
  };

  const submitChatQuestion = async (overrideQuestion?: string) => {
    const questionText = (overrideQuestion ?? chatQuestion).trim();
    if (!questionText) return;
    if (overrideQuestion) setChatQuestion(overrideQuestion);

    setChatLoading(true);
    setChatError(null);
    try {
      const bounds = resolveChatBounds();
      const resp = await askVideoChat({
        question: questionText,
        source_id: chatSourceId || null,
        ...bounds,
      });
      setChatResult(resp);
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "Failed to query Ask-the-Video AI");
    } finally {
      setChatLoading(false);
    }
  };

  const handleChatFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void submitChatQuestion();
  };

  const handleJumpToCitation = async (cit: ChatCitation) => {
    const targetTab = cit.type === "scene_description" ? "descriptions" : "events";
    setTab(targetTab);

    const existsInTab =
      targetTab === "descriptions"
        ? descriptions.some((d) => d.id === cit.id)
        : events.some((e) => e.id === cit.id);

    if (!existsInTab) {
      setQ("");
      setSourceId("");
      setEventType("");
      setModuleId("");
      setMinConfidence("");
      setFromLocal("");
      setToLocal("");
      try {
        const [evRows, descRows] = await Promise.all([
          fetchEvents({ limit: 200 }),
          fetchDescriptions({ limit: 100 }),
        ]);
        setEvents(evRows);
        setDescriptions(descRows);
      } catch {
        // Ignore refresh error; fallback below still scrolls if present
      }
    }

    setHighlightedId(cit.id);
    window.setTimeout(() => {
      const el = document.getElementById(`history-item-${cit.id}`);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 90);
    window.setTimeout(() => {
      setHighlightedId((prev) => (prev === cit.id ? null : prev));
    }, 2800);
  };

  const sourceNameMap = Object.fromEntries(sources.map((s) => [s.id, s.name]));
  const providerUnhealthy = health?.vlm_status === "unhealthy";

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-6 py-8 md:py-10">
      <div className="flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={() => onNavigate?.("/")}
          className="inline-flex items-center gap-1.5 font-mono text-xs text-[var(--text-secondary)] transition-colors hover:text-[var(--text-primary)] cursor-pointer"
        >
          <ArrowLeft className="size-3.5" />
          Back to Live Monitor
        </button>
        <div className="flex items-center gap-3">
          <Button variant="outline" size="sm" onClick={() => onNavigate?.("/sources")}>
            Sources
          </Button>
          <span className="font-mono text-xs text-[var(--text-secondary)]">
            {events.length} events · {descriptions.length} notes
          </span>
        </div>
      </div>

      <div className="border-b border-[var(--border-subtle)] pb-4">
        <h1 className="text-2xl font-bold tracking-tight text-[var(--text-primary)]">
          Events &amp; Search
        </h1>
        <p className="mt-1 font-mono text-xs text-[var(--text-secondary)]">
          Ask questions across recorded footage with verified citations, or filter object detections directly.
        </p>
      </div>

      {/* Ask the Video Chat Panel */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
          <div className="flex items-center gap-2">
            <MessageSquare className="size-4 text-[var(--accent-primary)]" />
            <h2 className="text-base font-semibold text-[var(--text-primary)]">
              Ask the Video
            </h2>
            <Badge tone="surface">
              {health?.vlm_provider ?? "gemini"} / {health?.vlm_model || "auto"}
            </Badge>
          </div>
          <AIDisclaimerBadge />
        </div>

        {providerUnhealthy && (
          <div className="flex items-start gap-2.5 rounded-lg border border-[var(--accent-primary)]/40 bg-[var(--bg-canvas)]/70 px-3.5 py-2.5 font-mono text-xs text-[var(--text-primary)]">
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-[var(--accent-bright)]" />
            <span>
              Active VLM provider is unhealthy ({health?.vlm_detail || "configure API key in backend/.env"}). Queries with zero matching evidence will still respond safely without calling the model.
            </span>
          </div>
        )}

        <form onSubmit={handleChatFormSubmit} className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <div className="relative min-w-[240px] flex-1">
              <Sparkles className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-[var(--accent-primary)]" />
              <input
                type="text"
                value={chatQuestion}
                onChange={(e) => setChatQuestion(e.target.value)}
                placeholder='Ask anything (e.g. "when did someone enter the room?" or "last 5 minutes")...'
                className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pr-3 pl-9 font-mono text-xs text-[var(--text-primary)] focus:border-[var(--accent-primary)] focus:outline-none"
              />
            </div>

            <select
              aria-label="Chat source filter"
              value={chatSourceId}
              onChange={(e) => setChatSourceId(e.target.value)}
              className="h-9 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)]"
            >
              <option value="">All Sources</option>
              {sources.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>

            <select
              aria-label="Chat time range"
              value={chatRange}
              onChange={(e) => setChatRange(e.target.value as ChatRangePreset)}
              className="h-9 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)]"
            >
              <option value="all">All Recorded Time</option>
              <option value="5m">Last 5 minutes</option>
              <option value="1h">Last 1 hour</option>
              <option value="today">Today</option>
              <option value="custom">Custom Window</option>
            </select>

            <Button type="submit" disabled={chatLoading || !chatQuestion.trim()}>
              {chatLoading ? (
                <>
                  <Loader2 className="size-3.5 animate-spin" /> Asking...
                </>
              ) : (
                <>
                  <Send className="size-3.5" /> Ask AI
                </>
              )}
            </Button>
          </div>

          {chatRange === "custom" && (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input
                type="datetime-local"
                value={chatFromLocal}
                onChange={(e) => setChatFromLocal(e.target.value)}
                className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)]"
              />
              <input
                type="datetime-local"
                value={chatToLocal}
                onChange={(e) => setChatToLocal(e.target.value)}
                className="h-8 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)]"
              />
            </div>
          )}

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[10px] tracking-wider text-[var(--text-secondary)] uppercase">
              Quick Prompts:
            </span>
            {[
              "When did someone enter the room?",
              "How many people were counted today?",
              "Did a car pass by?",
            ].map((sampleQ) => (
              <button
                key={sampleQ}
                type="button"
                onClick={() => void submitChatQuestion(sampleQ)}
                className="rounded-full border border-[var(--border-subtle)] bg-[var(--bg-panel)] px-2.5 py-1 font-mono text-[11px] text-[var(--text-secondary)] transition-colors hover:border-[var(--accent-primary)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                {sampleQ}
              </button>
            ))}
          </div>
        </form>

        {chatError && <ErrorBanner message={chatError} onDismiss={() => setChatError(null)} />}

        {chatLoading ? (
          <div className="space-y-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-panel)] p-4">
            <div className="flex items-center gap-2 font-mono text-xs text-[var(--accent-bright)]">
              <Loader2 className="size-4 animate-spin" />
              Searching FTS5 logs and grounding answer against retrieved events...
            </div>
            <div className="h-4 w-3/4 animate-pulse rounded bg-[var(--bg-elevated)]" />
            <div className="h-4 w-1/2 animate-pulse rounded bg-[var(--bg-elevated)]" />
          </div>
        ) : chatResult ? (
          <div className="space-y-3 rounded-lg border border-[var(--accent-primary)]/50 bg-[var(--bg-panel)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-[10px] tracking-wider text-[var(--text-secondary)] uppercase">
                Grounded Response
              </span>
              {chatResult.degraded ? (
                <Badge tone="outline">Generated from recorded events (AI unavailable)</Badge>
              ) : chatResult.is_ai_generated ? (
                <AIDisclaimerBadge text={chatResult.disclaimer} />
              ) : chatResult.citations.length === 0 ? (
                <Badge tone="surface">No Matching Evidence · Non-AI</Badge>
              ) : (
                <Badge tone="emerald">Deterministic Event Log · Non-AI</Badge>
              )}
            </div>
            <p className="text-sm leading-relaxed text-[var(--text-primary)]">
              {chatResult.answer}
            </p>

            {chatResult.citations.length > 0 ? (
              <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
                <div className="font-mono text-[10px] tracking-wider text-[var(--text-secondary)] uppercase">
                  Verified Citations ({chatResult.citations.length}) — click to inspect in timeline
                </div>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                  {chatResult.citations.map((cit) => (
                    <button
                      key={cit.id}
                      data-testid="chat-citation-chip"
                      type="button"
                      onClick={() => void handleJumpToCitation(cit)}
                      className="flex items-start gap-2.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 text-left transition-colors hover:border-[var(--accent-bright)] hover:bg-[var(--bg-elevated)] cursor-pointer"
                    >
                      {cit.thumbnail_url ? (
                        <img
                          src={cit.thumbnail_url}
                          alt={cit.text}
                          className="h-14 w-20 shrink-0 rounded border border-[var(--border-subtle)] object-cover"
                        />
                      ) : (
                        <div className="flex h-14 w-20 shrink-0 items-center justify-center rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] font-mono text-[10px] text-[var(--text-secondary)]">
                          No img
                        </div>
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-1">
                          <Badge tone="lime">{cit.type}</Badge>
                          <ArrowUpRight className="size-3.5 shrink-0 text-[var(--accent-bright)]" />
                        </div>
                        <p className="mt-1 line-clamp-2 text-xs font-medium text-[var(--text-primary)]">
                          {cit.text}
                        </p>
                        <div className="mt-1 truncate font-mono text-[10px] text-[var(--text-secondary)]">
                          {new Date(cit.timestamp).toLocaleString()} · {cit.id.slice(0, 8)}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="font-mono text-[11px] text-[var(--text-secondary)]">
                Citations: 0 (no matching evidence cited).
              </div>
            )}
          </div>
        ) : (
          <div className="rounded-lg border border-dashed border-[var(--border-subtle)] px-4 py-5 text-center font-mono text-xs text-[var(--text-secondary)]">
            Ask a natural-language question above to query recorded detections and AI scene logs with verified ID citations.
          </div>
        )}
      </Card>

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
                className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pr-3 pl-9 font-mono text-xs text-[var(--text-primary)] focus:border-[var(--accent-bright)] focus:outline-none"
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
              <Card
                id={`history-item-${ev.id}`}
                key={ev.id}
                interactive
                className={[
                  "flex flex-col justify-between p-4",
                  highlightedId === ev.id
                    ? "ring-2 ring-[var(--accent-bright)] bg-[var(--bg-elevated)]"
                    : "",
                ].join(" ")}
              >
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
                    <span className="text-[var(--accent-bright)]">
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
            <Card
              id={`history-item-${desc.id}`}
              key={desc.id}
              className={[
                "p-4",
                highlightedId === desc.id
                  ? "ring-2 ring-[var(--accent-bright)] bg-[var(--bg-elevated)]"
                  : "",
              ].join(" ")}
            >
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
