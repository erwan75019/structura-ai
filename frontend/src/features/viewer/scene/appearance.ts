import * as THREE from "three";

import type {
  ElementMeshMetrics,
  VisualizationMode,
} from "@/features/viewer/contracts";

export type QualitySeverity = "ok" | "warning" | "critical" | "unavailable";

export interface MetricRange {
  minimum: number;
  maximum: number;
}

export interface ElementAppearance {
  color: THREE.Color | null;
  severity: QualitySeverity;
}

export function qualitySeverity(metrics: ElementMeshMetrics | undefined): QualitySeverity {
  if (metrics === undefined) return "unavailable";
  if (
    metrics.non_manifold_edges.length > 0 ||
    metrics.non_manifold_vertex_indices.length > 0 ||
    metrics.degenerate_face_indices.length > 0 ||
    metrics.duplicate_face_groups.length > 0
  ) {
    return "critical";
  }
  if (!metrics.watertight || !metrics.winding_consistent || !metrics.volume_reliable) {
    return "warning";
  }
  return "ok";
}

export function metricRange(
  values: Array<number | null>,
  fallback: MetricRange = { minimum: 0, maximum: 1 },
): MetricRange {
  const finite = values.filter((value): value is number => value !== null && Number.isFinite(value));
  if (finite.length === 0) return fallback;
  const minimum = Math.min(...finite);
  const maximum = Math.max(...finite);
  return maximum === minimum ? { minimum, maximum: minimum + 1 } : { minimum, maximum };
}

function metricColor(value: number, range: MetricRange): THREE.Color {
  const ratio = Math.min(1, Math.max(0, (value - range.minimum) / (range.maximum - range.minimum)));
  return new THREE.Color().setHSL(0.54 - ratio * 0.38, 0.72, 0.52);
}

export function elementAppearance(
  mode: VisualizationMode,
  metrics: ElementMeshMetrics | undefined,
  range: MetricRange,
): ElementAppearance {
  const severity = qualitySeverity(metrics);
  if (mode === "materials") return { color: null, severity };
  if (mode === "quality") {
    const colors: Record<QualitySeverity, string> = {
      ok: "#35b987",
      warning: "#f0a23a",
      critical: "#e24e42",
      unavailable: "#77808b",
    };
    return { color: new THREE.Color(colors[severity]), severity };
  }
  if (metrics === undefined) return { color: new THREE.Color("#77808b"), severity };
  const value = mode === "surface" ? metrics.surface_area_m2 : metrics.volume_m3;
  if (value === null || (mode === "volume" && !metrics.volume_reliable)) {
    return { color: new THREE.Color("#77808b"), severity };
  }
  return { color: metricColor(value, range), severity };
}
