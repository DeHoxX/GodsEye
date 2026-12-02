import React, { useEffect, useState } from "react";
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

export const SettingsPage: React.FC<SettingsPageProps> = ({ onNavigate: _onNavigate }) => {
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
      <div className="mx-auto w-full max-w-4xl space-y-4 px-4 py-6">
        <div className="text-xs text-muted-foreground">Loading settings...</div>
        <div className="h-40 animate-pulse rounded-xl border border-border bg-card" />
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-4xl space-y-5 px-4 py-6">
      <div className="border-b border-border/60 pb-3">
        <h1 className="font-heading text-2xl font-bold tracking-tight text-foreground">
          System Settings
        </h1>
        <p className="mt-0.5 text-sm text-muted-foreground">
          Configure VLM cadence, thresholds, and retention.
        </p>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {savedBanner && (
        <div className="rounded-xl border border-[var(--status-success-border)] bg-[var(--status-success-bg)] px-4 py-2.5 text-xs text-[var(--status-success)]">
          Runtime settings persisted to SQLite and applied live.
        </div>
      )}

      <form onSubmit={handleSave} className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="space-y-4 p-5 lg:col-span-6">
          <div className="border-b border-border/60 pb-3">
            <h2 className="text-sm font-semibold text-foreground">
              Vision-Language Model (VLM)
            </h2>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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
                className="h-9 w-full rounded-lg border border-line-strong bg-surface-input px-2.5 text-xs text-foreground focus:border-brand-accent focus:outline-none"
              >
                <option value="gemini">gemini</option>
                <option value="claude">claude</option>
                <option value="qwen_local">qwen_local</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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

          <div className="space-y-2 border-t border-border/60 pt-3">
            <div className="text-xs font-medium text-muted-foreground">
              API Keys (<span className="font-mono">backend/.env</span>)
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 py-1">
              <span className="font-mono text-xs text-foreground">
                GEMINI_API_KEY
              </span>
              <Badge tone={settings.gemini_api_key_configured ? "success" : "surface"}>
                {settings.gemini_api_key_configured ? "Configured" : "Not set"}
              </Badge>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 py-1">
              <span className="font-mono text-xs text-foreground">
                ANTHROPIC_API_KEY
              </span>
              <Badge tone={settings.anthropic_api_key_configured ? "success" : "surface"}>
                {settings.anthropic_api_key_configured ? "Configured" : "Not set"}
              </Badge>
            </div>
            <p className="text-xs text-muted-foreground">
              Active Gemini model:{" "}
              <span className="font-mono text-foreground">{settings.gemini_model || "(auto)"}</span>
            </p>
          </div>
        </Card>

        <Card className="space-y-4 p-5 lg:col-span-6">
          <div className="border-b border-border/60 pb-3">
            <h2 className="text-sm font-semibold text-foreground">
              Detection Thresholds &amp; Retention
            </h2>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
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

          <div className="border-t border-border/60 pt-3 text-xs text-muted-foreground">
            Storage used:{" "}
            <span className="font-mono font-semibold text-foreground">
              {(settings.storage_bytes / (1024 * 1024)).toFixed(2)} MB
            </span>
          </div>

          <div className="flex justify-end pt-2">
            <Button type="submit" disabled={saving}>
              {saving ? "Saving..." : "Save Settings"}
            </Button>
          </div>
        </Card>
      </form>
    </div>
  );
};
