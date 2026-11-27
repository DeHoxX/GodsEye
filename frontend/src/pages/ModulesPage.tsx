import React from "react";
import { Boxes } from "lucide-react";
import type { SourceItem } from "../types/api";
import { Badge, Card, EmptyStateCard, SectionEyebrow } from "../components/ui/Primitives";

interface ModulesPageProps {
  sources: SourceItem[];
}

export const ModulesPage: React.FC<ModulesPageProps> = ({ sources }) => {
  const previewModules = [
    {
      id: "person_counter",
      name: "Person Counter",
      desc: "Tracks active headcount transitions and peak threshold crossing per camera.",
      events: ["person_count_threshold"],
    },
    {
      id: "loitering",
      name: "Loitering Detector",
      desc: "Flags tracks dwelling inside the frame longer than a configurable duration.",
      events: ["loitering_detected"],
    },
    {
      id: "zone_intrusion",
      name: "Zone Intrusion ROI",
      desc: "Interactive polygon ROI with centroid containment checks per camera.",
      events: ["zone_intrusion"],
    },
  ];

  return (
    <div className="space-y-6">
      <div className="border-b border-[var(--border-subtle)] pb-5">
        <SectionEyebrow>Milestone E Preview · Per-Source Detection Modules</SectionEyebrow>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-[var(--text-primary)] sm:text-3xl">
          Detection Modules
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Pluggable analytics adapters configured independently per camera ({sources.length} sources registered).
        </p>
      </div>

      {sources.length === 0 ? (
        <EmptyStateCard
          icon={<Boxes className="size-5" />}
          title="Add a source to configure modules"
          description="Register at least one camera or video stream on the Sources page before enabling analytics modules."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {previewModules.map((mod) => (
            <Card key={mod.id} interactive className="p-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-[var(--text-primary)]">{mod.name}</h2>
                <Badge tone="surface">Preview Shell</Badge>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-[var(--text-secondary)]">
                {mod.desc}
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {mod.events.map((ev) => (
                  <Badge key={ev} tone="outline">
                    {ev}
                  </Badge>
                ))}
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
};
