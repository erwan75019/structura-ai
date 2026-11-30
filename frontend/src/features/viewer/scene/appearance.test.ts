import { describe, expect, it } from "vitest";

import type { ElementMeshMetrics } from "@/features/viewer/contracts";
import {
  elementAppearance,
  metricRange,
  qualitySeverity,
} from "@/features/viewer/scene/appearance";

function metrics(overrides: Partial<ElementMeshMetrics> = {}): ElementMeshMetrics {
  return {
    vertex_count: 8,
    face_count: 12,
    surface_area_m2: 6,
    volume_m3: 1,
    volume_reliable: true,
    volume_reliability_issues: [],
    watertight: true,
    winding_consistent: true,
    degenerate_face_indices: [],
    duplicate_face_groups: [],
    non_manifold_edges: [],
    non_manifold_vertex_indices: [],
    connected_component_count: 1,
    dimensions_m: [1, 1, 1],
    ...overrides,
  };
}

describe("mesh appearance", () => {
  it("classifies unavailable, valid, warning and critical evidence", () => {
    expect(qualitySeverity(undefined)).toBe("unavailable");
    expect(qualitySeverity(metrics())).toBe("ok");
    expect(qualitySeverity(metrics({ watertight: false }))).toBe("warning");
    expect(qualitySeverity(metrics({ degenerate_face_indices: [2] }))).toBe("critical");
    expect(qualitySeverity(metrics({ duplicate_face_groups: [[1, 2]] }))).toBe("critical");
    expect(qualitySeverity(metrics({ non_manifold_edges: [[0, 1]] }))).toBe("critical");
    expect(qualitySeverity(metrics({ non_manifold_vertex_indices: [3] }))).toBe("critical");
  });

  it("derives finite ranges with stable fallbacks", () => {
    expect(metricRange([null, Number.NaN])).toEqual({ minimum: 0, maximum: 1 });
    expect(metricRange([4, 4])).toEqual({ minimum: 4, maximum: 5 });
    expect(metricRange([8, 2, null])).toEqual({ minimum: 2, maximum: 8 });
  });

  it("preserves material colors and maps quantitative evidence", () => {
    expect(elementAppearance("materials", metrics(), { minimum: 0, maximum: 10 }).color).toBeNull();
    const surface = elementAppearance("surface", metrics(), { minimum: 0, maximum: 12 });
    expect(surface.color).not.toBeNull();
    expect(surface.severity).toBe("ok");
    const low = elementAppearance("surface", metrics({ surface_area_m2: -5 }), {
      minimum: 0,
      maximum: 10,
    });
    const high = elementAppearance("surface", metrics({ surface_area_m2: 20 }), {
      minimum: 0,
      maximum: 10,
    });
    expect(low.color?.getHex()).not.toBe(high.color?.getHex());
  });

  it("marks missing and unreliable volume evidence as neutral", () => {
    const missing = elementAppearance("volume", undefined, { minimum: 0, maximum: 1 });
    const unreliable = elementAppearance(
      "volume",
      metrics({ volume_m3: 2, volume_reliable: false }),
      { minimum: 0, maximum: 3 },
    );
    expect(missing.color?.getHexString()).toBe("77808b");
    expect(unreliable.color?.getHexString()).toBe("77808b");
    expect(elementAppearance("quality", metrics({ watertight: false }), {
      minimum: 0,
      maximum: 1,
    }).color?.getHexString()).toBe("f0a23a");
  });
});
