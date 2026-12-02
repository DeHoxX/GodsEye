import React, { useEffect, useState } from "react";
import { ArrowLeft, CheckCircle2, HardDrive, KeyRound, Save, Sparkles } from "lucide-react";
import { fetchSettings, patchSettings } from "../api/client";
import type { AppSettingsView } from "../types/api";
import {
  Badge,
  Button,
  Card,
  ErrorBanner,
} from "../components/ui/Primitives";
import type { NavRoute } from "../components/shell/Sidebar";

interface SettingsPageProps {
  onNavigate?: (route: NavRoute) => void;
}

export const SettingsPage: React.FC<SettingsPageProps> = ({ onNavigate }) => {
  const [settings, setSettings] = useState<AppSettingsView | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedBanner, setSavedBanner] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const data = await fetchSettings();
        setSettings(data);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load settings");
      }
    };
    void load();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setError(null);
    setSavedBanner(false);
    try {
      const updated = await patchSettings({
        vlm_provider: settings.vlm_provider,
        vlm_interval_sec: settings.vlm_interval_sec,
        qwen_base_url: settings.qwen_base_url,
        qwen_model: settings.qwen_model,
        stationary_seconds: settings.stationary_seconds,
        yolo_conf: settings.yolo_conf,
        default_frame_skip: settings.default_frame_skip,
        retention_days: settings.retention_days,
        max_storage_mb: settings.max_storage_mb,
      });
      setSettings(updated);
      setSavedBanner(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  if (!settings) {
    return (
      <div className="mx-auto min-h-screen max-w-4xl space-y-4 px-4 py-12 md:py-16">
        <div className="font-mono text-xs text-muted-foreground">Loading runtime settings...</div>
        <div className="h-40 animate-pulse rounded-xl border border-border bg-card" />
      </div>
    );
  }

  return (
    <div className="mx-auto min-h-screen max-w-4xl space-y-6 px-4 py-12 md:py-16">
      <div className="flex items-center justify-between gap-3 border-b border-border/40 pb-4">
        <a
          href="/"
          onClick={(e) => {
            e.preventDefault();
            onNavigate?.("/");
          }}
          className="inline-flex items-center gap-1.5 font-mono text-xs text-muted-foreground transition-colors hover:text-foreground cursor-pointer"
        >
          <ArrowLeft className="size-3.5" />
          Back to Live Monitor
        </a>
        <span className="font-mono text-xs text-muted-foreground">
          Runtime Configuration
        </span>
      </div>

      <div className="space-y-1">
        <h1 className="font-heading text-2xl md:text-3xl font-bold tracking-tight text-foreground">
          System Settings
        </h1>
        <p className="text-sm text-muted-foreground">
          Configure AI scene narration cadence, detection thresholds, and storage retention. Secrets stay in backend/.env.
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {savedBanner && (
        <div className="flex items-center gap-2 rounded-xl border border-[var(--status-success-border)] bg-[var(--status-success-bg)] px-4 py-2.5 font-mono text-xs text-[var(--status-success)]">
          <CheckCircle2 className="size-4" />
          Runtime settings persisted to SQLite and applied live.
        </div>
      )}

      <form onSubmit={handleSave} className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="space-y-4 p-5 lg:col-span-6">
          <div className="flex items-center gap-2 border-b border-border/60 pb-3">
            <Sparkles className="size-4 text-rust dark:text-brand-accent" />
            <h2 className="text-sm font-semibold text-foreground">
              Vision-Language Model (VLM)
            </h2>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Active Provider
              </label>
              <select
                value={settings.vlm_provider}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    vlm_provider: e.target.value as AppSettingsView["vlm_provider"],
                  })
                }
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-2.5 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              >
                <option value="gemini">gemini</option>
                <option value="claude">claude</option>
                <option value="qwen_local">qwen_local</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Description Interval (sec)
              </label>
              <input
                type="number"
                min={0.5}
                max={60}
                step="0.5"
                value={settings.vlm_interval_sec}
                onChange={(e) =>
                  setSettings({ ...settings, vlm_interval_sec: Number(e.target.value) })
                }
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Local Qwen Base URL
              </label>
              <input
                type="text"
                value={settings.qwen_base_url}
                onChange={(e) => setSettings({ ...settings, qwen_base_url: e.target.value })}
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Local Qwen Model
              </label>
              <input
                type="text"
                value={settings.qwen_model}
                onChange={(e) => setSettings({ ...settings, qwen_model: e.target.value })}
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>
          </div>

          <div className="rounded-lg border border-border bg-surface p-3.5">
            <div className="mb-2 flex items-center gap-2 font-mono text-[11px] text-muted-foreground uppercase">
              <KeyRound className="size-3.5 text-rust dark:text-brand-accent" />
              API Key Status (Read-Only from backend/.env)
            </div>
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2">
                <span className="font-mono text-xs text-foreground">
                  GEMINI_API_KEY
                </span>
                <Badge tone={settings.gemini_api_key_configured ? "success" : "surface"}>
                  {settings.gemini_api_key_configured ? "Configured" : "Not set"}
                </Badge>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2">
                <span className="font-mono text-xs text-foreground">
                  ANTHROPIC_API_KEY
                </span>
                <Badge tone={settings.anthropic_api_key_configured ? "success" : "surface"}>
                  {settings.anthropic_api_key_configured ? "Configured" : "Not set"}
                </Badge>
              </div>
            </div>
            <p className="mt-2 font-mono text-[11px] text-muted-foreground">
              Active Gemini model: <span className="text-foreground font-semibold">{settings.gemini_model || "(auto)"}</span>
            </p>
          </div>
        </Card>

        <Card className="space-y-4 p-5 lg:col-span-6">
          <div className="flex items-center gap-2 border-b border-border/60 pb-3">
            <HardDrive className="size-4 text-rust dark:text-brand-accent" />
            <h2 className="text-sm font-semibold text-foreground">
              Detection Thresholds &amp; Retention
            </h2>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                YOLO Conf
              </label>
              <input
                type="number"
                min={0.05}
                max={0.95}
                step="0.05"
                value={settings.yolo_conf}
                onChange={(e) => setSettings({ ...settings, yolo_conf: Number(e.target.value) })}
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Stationary (sec)
              </label>
              <input
                type="number"
                min={1}
                max={600}
                step="1"
                value={settings.stationary_seconds}
                onChange={(e) =>
                  setSettings({ ...settings, stationary_seconds: Number(e.target.value) })
                }
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Default Skip
              </label>
              <input
                type="number"
                min={1}
                max={30}
                value={settings.default_frame_skip}
                onChange={(e) =>
                  setSettings({ ...settings, default_frame_skip: Number(e.target.value) })
                }
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Retention Days
              </label>
              <input
                type="number"
                min={1}
                max={365}
                value={settings.retention_days}
                onChange={(e) =>
                  setSettings({ ...settings, retention_days: Number(e.target.value) })
                }
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block font-mono text-[11px] text-muted-foreground uppercase">
                Max Storage (MB)
              </label>
              <input
                type="number"
                min={32}
                max={51200}
                value={settings.max_storage_mb}
                onChange={(e) =>
                  setSettings({ ...settings, max_storage_mb: Number(e.target.value) })
                }
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-3 font-mono text-xs text-foreground focus:border-brand-accent focus:outline-none"
              />
            </div>
          </div>

          <div className="rounded-lg border border-border bg-surface px-3.5 py-2.5 font-mono text-xs text-muted-foreground">
            Current SQLite + Thumbnails footprint:{" "}
            <span className="font-semibold text-foreground">
              {(settings.storage_bytes / (1024 * 1024)).toFixed(2)} MB
            </span>
          </div>

          <div className="flex justify-end pt-2">
            <Button type="submit" disabled={saving}>
              <Save className="size-3.5" />
              {saving ? "Saving..." : "Save Settings"}
            </Button>
          </div>
        </Card>
      </form>
    </div>
  );
};
