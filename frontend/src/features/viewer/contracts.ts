export const UNASSIGNED_STOREY_ID = "__unassigned__";

export type ThemeMode = "dark" | "light";
export type VisualizationMode = "materials" | "surface" | "volume" | "quality";
export type SectionAxis = "x" | "y" | "z";

export interface StoreyReference {
  global_id: string;
  name: string | null;
}

export interface RevisionElement {
  entity_id: number;
  global_id: string;
  ifc_class: string;
  name: string | null;
  predefined_type: string | null;
  storey_global_id: string | null;
  storey_name: string | null;
  metadata: Record<string, unknown>;
}

export interface RevisionDetail {
  id: string;
  project_id: string;
  revision_number: number;
  source_filename: string;
  source_sha256: string;
  ifc_schema: string;
  size_bytes: number;
  element_count: number;
  created_at: string;
  elements: RevisionElement[];
}

export interface ElementMeshMetrics {
  vertex_count: number;
  face_count: number;
  surface_area_m2: number;
  volume_m3: number | null;
  volume_reliable: boolean;
  volume_reliability_issues: string[];
  watertight: boolean;
  winding_consistent: boolean;
  degenerate_face_indices: number[];
  duplicate_face_groups: number[][];
  non_manifold_edges: number[][];
  non_manifold_vertex_indices: number[];
  connected_component_count: number;
  dimensions_m: number[];
}

export interface ElementMeshReport {
  entity_id: number;
  global_id: string;
  name: string | null;
  ifc_class: string;
  predefined_type: string | null;
  storey: StoreyReference | null;
  metrics: ElementMeshMetrics;
}

export interface MeshStatistics {
  analyzed_elements: number;
  total_triangles: number;
  total_surface_area_m2: number;
  watertight_elements: number;
  reliable_volume_elements: number;
  reliable_volume_sum_m3: number;
  mesh_failed_elements: number;
}

export interface MeshReport {
  source: string;
  schema: string;
  coordinate_space: "local" | "world";
  length_unit: string;
  area_unit: string;
  volume_unit: string;
  source_length_unit: string;
  source_unit_scale_to_metre: number;
  statistics: MeshStatistics;
  elements: ElementMeshReport[];
  geometry_issues: unknown[];
  mesh_issues: unknown[];
}

export interface MeshAnalysisEnvelope {
  result: MeshReport;
}

export interface ModelBundle {
  modelUrl: string;
  meshReport: MeshReport | null;
  revision: RevisionDetail | null;
  label: string;
  warning: string | null;
  requestId: string | null;
  release: (() => void) | null;
}

export interface ViewerErrorShape {
  code: string;
  message: string;
  requestId: string | null;
}

export function isUuid(value: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(
    value,
  );
}
