import React, { useEffect, useState } from "react";
import { Bell, Plus, Trash2 } from "lucide-react";
import { createTrigger, deleteTrigger, fetchTriggers } from "../api/client";
import type { SourceItem, TriggerActionType, TriggerRuleItem } from "../types/api";
import {
  Badge,
  Button,
  Card,
  EmptyStateCard,
  ErrorBanner,
  SectionEyebrow,
} from "../components/ui/Primitives";

interface TriggersPageProps {
  sources: SourceItem[];
}

export const TriggersPage: React.FC<TriggersPageProps> = ({ sources }) => {
  const [rules, setRules] = useState<TriggerRuleItem[]>([]);
  const [name, setName] = useState("Entry Alert Draft");
  const [sourceId, setSourceId] = useState("");
  const [eventType, setEventType] = useState("zone_intrusion");
  const [minConf, setMinConf] = useState(0.5);
  const [actionType, setActionType] = useState<TriggerActionType>("log_only");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadRules = async () => {
    try {
      const items = await fetchTriggers();
      setRules(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load trigger drafts");
    }
  };

  useEffect(() => {
    void loadRules();
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await createTrigger({
        name: name.trim(),
        source_id: sourceId || null,
        event_type: eventType.trim(),
        min_confidence: Number(minConf) || 0.5,
        action_type: actionType,
        enabled: false,
      });
      await loadRules();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save draft trigger");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: string) => {
    setBusy(true);
    setError(null);
    try {
      await deleteTrigger(id);
      await loadRules();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete trigger");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border-subtle)] pb-5">
        <div>
          <SectionEyebrow>Coming Soon · Milestone F Outbound Automation</SectionEyebrow>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-[var(--text-primary)] sm:text-3xl">
            Triggers &amp; Alerts Preview
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Draft event-to-action rules stored in SQLite as dry-run previews. Live webhook, MQTT, Telegram, and push dispatch activates in Milestone (f).
          </p>
        </div>
        <Badge tone="accent">DRY-RUN PREVIEW ONLY</Badge>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="p-5 lg:col-span-5">
          <h2 className="mb-4 text-sm font-semibold text-[var(--text-primary)]">
            Draft Trigger Rule
          </h2>
          <form onSubmit={handleCreate} className="space-y-3.5">
            <div>
              <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                Rule Name
              </label>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm text-[var(--text-primary)]"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                  Event Type
                </label>
                <input
                  type="text"
                  required
                  value={eventType}
                  onChange={(e) => setEventType(e.target.value)}
                  className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 font-mono text-xs text-[var(--text-primary)]"
                />
              </div>
              <div>
                <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                  Action Target
                </label>
                <select
                  value={actionType}
                  onChange={(e) => setActionType(e.target.value as TriggerActionType)}
                  className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)]"
                >
                  <option value="log_only">log_only</option>
                  <option value="webhook">webhook (Milestone F)</option>
                  <option value="mqtt">mqtt (Milestone F)</option>
                  <option value="telegram">telegram (Milestone F)</option>
                  <option value="push">push (Milestone F)</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                  Source Scope
                </label>
                <select
                  value={sourceId}
                  onChange={(e) => setSourceId(e.target.value)}
                  className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)]"
                >
                  <option value="">Any source</option>
                  {sources.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block font-mono text-[11px] text-[var(--text-secondary)] uppercase">
                  Min Confidence
                </label>
                <input
                  type="number"
                  min={0}
                  max={1}
                  step="0.05"
                  value={minConf}
                  onChange={(e) => setMinConf(Number(e.target.value))}
                  className="h-9 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 font-mono text-xs text-[var(--text-primary)]"
                />
              </div>
            </div>

            <Button type="submit" disabled={busy}>
              <Plus className="size-3.5" /> Save Dry-Run Rule
            </Button>
          </form>
        </Card>

        <div className="space-y-3 lg:col-span-7">
          {rules.length === 0 ? (
            <EmptyStateCard
              icon={<Bell className="size-5" />}
              title="No trigger drafts saved"
              description="Draft rules here to prepare alert thresholds ahead of Milestone (f) Ask-the-Video & Automation."
            />
          ) : (
            rules.map((rule) => (
              <Card key={rule.id} className="flex items-center justify-between gap-3 p-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                      {rule.name}
                    </h3>
                    <Badge tone="accent">DRY-RUN</Badge>
                    <Badge tone="surface">{rule.action_type}</Badge>
                  </div>
                  <p className="mt-1 font-mono text-xs text-[var(--text-secondary)]">
                    On <span className="text-[var(--text-primary)]">{rule.event_type}</span> (conf &ge;{" "}
                    {(rule.min_confidence * 100).toFixed(0)}%) · Scope: {rule.source_id ?? "All sources"}
                  </p>
                </div>
                <Button
                  size="icon"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => handleDelete(rule.id)}
                  title="Delete draft rule"
                >
                  <Trash2 className="size-4" />
                </Button>
              </Card>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
