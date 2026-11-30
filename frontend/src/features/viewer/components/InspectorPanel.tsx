"use client";

import { AlertTriangle, Box, Database, Ruler, ShieldCheck } from "lucide-react";

import type { ElementMeshReport, MeshReport } from "@/features/viewer/contracts";
import { qualitySeverity } from "@/features/viewer/scene/appearance";
import type { SceneManifestElement } from "@/features/viewer/scene/BimViewport";

interface InspectorPanelProps {
  element: SceneManifestElement | null;
  report: ElementMeshReport | null;
  modelReport: MeshReport | null;
  sourceLabel: string;
}

function metric(value: number | null | undefined, unit: string, digits = 3): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "Unavailable";
  return `${new Intl.NumberFormat("en", { maximumFractionDigits: digits }).format(value)} ${unit}`;
}

function qualityLabel(report: ElementMeshReport | null): string {
  const severity = qualitySeverity(report?.metrics);
  return severity === "ok"
    ? "Validated topology"
    : severity === "warning"
      ? "Review required"
      : severity === "critical"
        ? "Mesh anomaly"
        : "No quality evidence";
}

export function InspectorPanel({
  element,
  report,
  modelReport,
  sourceLabel,
}: InspectorPanelProps): React.ReactNode {
  if (element === null) {
    return (
      <aside className="inspector-panel" aria-label="IFC evidence inspector">
        <div className="panel-heading">
          <div>
            <span className="eyebrow">EVIDENCE</span>
            <h2>Model summary</h2>
          </div>
          <Database size={18} aria-hidden="true" />
        </div>
        <div className="inspector-empty">
          <Box size={30} aria-hidden="true" />
          <strong>Select an element</strong>
          <p>Pick geometry in the viewport or use the spatial tree for keyboard access.</p>
        </div>
        <dl className="summary-grid">
          <div>
            <dt>Source</dt>
            <dd>{sourceLabel}</dd>
          </div>
          <div>
            <dt>Analyzed elements</dt>
            <dd>{modelReport?.statistics.analyzed_elements ?? "—"}</dd>
          </div>
          <div>
            <dt>Triangles</dt>
            <dd>{modelReport?.statistics.total_triangles.toLocaleString() ?? "—"}</dd>
          </div>
          <div>
            <dt>Total surface</dt>
            <dd>{metric(modelReport?.statistics.total_surface_area_m2, "m²")}</dd>
          </div>
          <div>
            <dt>Reliable volume</dt>
            <dd>{metric(modelReport?.statistics.reliable_volume_sum_m3, "m³")}</dd>
          </div>
        </dl>
      </aside>
    );
  }

  const severity = qualitySeverity(report?.metrics);
  return (
    <aside className="inspector-panel" aria-label="IFC evidence inspector">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">IFC ELEMENT</span>
          <h2>{element.name || "Unnamed element"}</h2>
        </div>
        <span className={`quality-dot quality-${severity}`} aria-hidden="true" />
      </div>

      <div className={`quality-banner quality-${severity}`}>
        {severity === "ok" ? (
          <ShieldCheck size={16} aria-hidden="true" />
        ) : (
          <AlertTriangle size={16} aria-hidden="true" />
        )}
        <span>{qualityLabel(report)}</span>
      </div>

      <section className="inspector-section" aria-labelledby="identity-heading">
        <h3 id="identity-heading">Identity</h3>
        <dl className="property-list">
          <div>
            <dt>GlobalId</dt>
            <dd><code>{element.globalId}</code></dd>
          </div>
          <div>
            <dt>IFC class</dt>
            <dd>{element.ifcClass}</dd>
          </div>
          <div>
            <dt>Entity ID</dt>
            <dd>#{element.entityId}</dd>
          </div>
          <div>
            <dt>Predefined type</dt>
            <dd>{element.predefinedType ?? "Not assigned"}</dd>
          </div>
        </dl>
      </section>

      <section className="inspector-section" aria-labelledby="measurements-heading">
        <h3 id="measurements-heading"><Ruler size={14} aria-hidden="true" /> Measurements</h3>
        <dl className="measurement-grid">
          <div>
            <dt>Surface</dt>
            <dd>{metric(report?.metrics.surface_area_m2, "m²")}</dd>
          </div>
          <div>
            <dt>Volume</dt>
            <dd>
              {report?.metrics.volume_reliable
                ? metric(report.metrics.volume_m3, "m³")
                : "Unreliable"}
            </dd>
          </div>
          <div>
            <dt>Vertices</dt>
            <dd>{report?.metrics.vertex_count.toLocaleString() ?? "—"}</dd>
          </div>
          <div>
            <dt>Triangles</dt>
            <dd>{report?.metrics.face_count.toLocaleString() ?? "—"}</dd>
          </div>
        </dl>
        {report !== null && !report.metrics.volume_reliable ? (
          <p className="evidence-note">
            Physical volume is withheld: {report.metrics.volume_reliability_issues.join(", ")}.
          </p>
        ) : null}
      </section>

      <section className="inspector-section" aria-labelledby="topology-heading">
        <h3 id="topology-heading">Topology evidence</h3>
        <ul className="evidence-list">
          <li><span>Watertight</span><strong>{report?.metrics.watertight ? "Yes" : "No"}</strong></li>
          <li><span>Winding</span><strong>{report?.metrics.winding_consistent ? "Consistent" : "Review"}</strong></li>
          <li><span>Components</span><strong>{report?.metrics.connected_component_count ?? "—"}</strong></li>
          <li><span>Degenerate faces</span><strong>{report?.metrics.degenerate_face_indices.length ?? "—"}</strong></li>
          <li><span>Duplicate groups</span><strong>{report?.metrics.duplicate_face_groups.length ?? "—"}</strong></li>
          <li><span>Non-manifold edges</span><strong>{report?.metrics.non_manifold_edges.length ?? "—"}</strong></li>
        </ul>
      </section>
    </aside>
  );
}
