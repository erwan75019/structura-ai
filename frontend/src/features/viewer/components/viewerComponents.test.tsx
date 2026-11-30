import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { InspectorPanel } from "@/features/viewer/components/InspectorPanel";
import { ModelNavigator } from "@/features/viewer/components/ModelNavigator";
import { ViewerToolbar } from "@/features/viewer/components/ViewerToolbar";
import type { ElementMeshReport, MeshReport } from "@/features/viewer/contracts";
import type { SceneManifest } from "@/features/viewer/scene/BimViewport";

const manifest: SceneManifest = {
  storeys: [
    { id: "ground", name: "Ground floor", elementCount: 1 },
    { id: "roof", name: "Roof", elementCount: 1 },
  ],
  elements: [
    {
      globalId: "wall-id",
      entityId: 10,
      ifcClass: "IfcWall",
      name: "External wall",
      predefinedType: "STANDARD",
      storeyId: "ground",
      materialIssue: null,
    },
    {
      globalId: "slab-id",
      entityId: 11,
      ifcClass: "IfcSlab",
      name: "Roof slab",
      predefinedType: null,
      storeyId: "roof",
      materialIssue: null,
    },
  ],
};

const report: ElementMeshReport = {
  entity_id: 10,
  global_id: "wall-id",
  name: "External wall",
  ifc_class: "IfcWall",
  predefined_type: "STANDARD",
  storey: { global_id: "ground", name: "Ground floor" },
  metrics: {
    vertex_count: 8,
    face_count: 12,
    surface_area_m2: 14.25,
    volume_m3: 2.5,
    volume_reliable: true,
    volume_reliability_issues: [],
    watertight: true,
    winding_consistent: true,
    degenerate_face_indices: [],
    duplicate_face_groups: [],
    non_manifold_edges: [],
    non_manifold_vertex_indices: [],
    connected_component_count: 1,
    dimensions_m: [1, 2, 3],
  },
};

describe("ModelNavigator", () => {
  it("filters visible IFC elements and exposes storey controls", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const onToggleStorey = vi.fn();
    const onShowAll = vi.fn();
    const onHideAll = vi.fn();
    render(
      <ModelNavigator
        manifest={manifest}
        visibleStoreys={["ground", "roof"]}
        selectedGlobalId={null}
        onSelect={onSelect}
        onToggleStorey={onToggleStorey}
        onShowAll={onShowAll}
        onHideAll={onHideAll}
      />,
    );

    await user.type(screen.getByRole("searchbox"), "wall-id");
    expect(screen.getByRole("button", { name: /External wall/ })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Roof slab/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /External wall/ }));
    await user.click(screen.getByRole("checkbox", { name: /Ground floor/ }));
    await user.click(screen.getByRole("button", { name: /Show all/ }));
    await user.click(screen.getByRole("button", { name: /Hide all/ }));
    expect(onSelect).toHaveBeenCalledWith("wall-id");
    expect(onToggleStorey).toHaveBeenCalledWith("ground");
    expect(onShowAll).toHaveBeenCalledOnce();
    expect(onHideAll).toHaveBeenCalledOnce();
  });

  it("shows an explicit empty filter result", () => {
    render(
      <ModelNavigator
        manifest={manifest}
        visibleStoreys={[]}
        selectedGlobalId={null}
        onSelect={vi.fn()}
        onToggleStorey={vi.fn()}
        onShowAll={vi.fn()}
        onHideAll={vi.fn()}
      />,
    );
    expect(screen.getByText("No visible element matches this filter.")).toBeVisible();
  });
});

describe("InspectorPanel", () => {
  it("presents model evidence before an element is selected", () => {
    const modelReport = {
      statistics: {
        analyzed_elements: 7,
        total_triangles: 185,
        total_surface_area_m2: 280.065,
        reliable_volume_sum_m3: 23.37,
      },
    } as MeshReport;
    render(
      <InspectorPanel
        element={null}
        report={null}
        modelReport={modelReport}
        sourceLabel="Building Architecture.ifc"
      />,
    );
    expect(screen.getByText("Select an element")).toBeVisible();
    expect(screen.getByText("185")).toBeVisible();
    expect(screen.getByText(/280.065 m²/)).toBeVisible();
  });

  it("preserves identity and physical evidence for the selected IFC element", () => {
    render(
      <InspectorPanel
        element={manifest.elements[0] ?? null}
        report={report}
        modelReport={null}
        sourceLabel="model.ifc"
      />,
    );
    expect(screen.getByText("wall-id")).toBeVisible();
    expect(screen.getByText("IfcWall")).toBeVisible();
    expect(screen.getByText("Validated topology")).toBeVisible();
    expect(screen.getByText("14.25 m²")).toBeVisible();
    expect(screen.getByText("2.5 m³")).toBeVisible();
  });

  it("withholds unreliable volume and reports quality issues", () => {
    const invalid = {
      ...report,
      metrics: {
        ...report.metrics,
        volume_reliable: false,
        volume_m3: null,
        watertight: false,
        volume_reliability_issues: ["open_boundary"],
      },
    };
    render(
      <InspectorPanel
        element={manifest.elements[0] ?? null}
        report={invalid}
        modelReport={null}
        sourceLabel="model.ifc"
      />,
    );
    expect(screen.getByText("Review required")).toBeVisible();
    expect(screen.getByText("Unreliable")).toBeVisible();
    expect(screen.getByText(/open_boundary/)).toBeVisible();
  });
});

describe("ViewerToolbar", () => {
  it("dispatches visualization, camera and reset commands", async () => {
    const user = userEvent.setup();
    const onVisualization = vi.fn();
    const onResetCamera = vi.fn();
    const onResetTools = vi.fn();
    render(
      <ViewerToolbar
        opacity={1}
        visualization="materials"
        sectionEnabled={false}
        sectionAxis="y"
        sectionOffset={0}
        explodeFactor={0}
        metricsAvailable
        cameraDirty
        onOpacity={vi.fn()}
        onVisualization={onVisualization}
        onToggleSection={vi.fn()}
        onSectionAxis={vi.fn()}
        onSectionOffset={vi.fn()}
        onExplode={vi.fn()}
        onResetCamera={onResetCamera}
        onResetTools={onResetTools}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Quality" }));
    await user.click(screen.getByRole("button", { name: /Reset view/ }));
    await user.click(screen.getByRole("button", { name: "Reset tools" }));
    expect(onVisualization).toHaveBeenCalledWith("quality");
    expect(onResetCamera).toHaveBeenCalledOnce();
    expect(onResetTools).toHaveBeenCalledOnce();
  });

  it("changes display and section parameters", async () => {
    const user = userEvent.setup();
    const onOpacity = vi.fn();
    const onExplode = vi.fn();
    const onToggleSection = vi.fn();
    const onSectionAxis = vi.fn();
    const onSectionOffset = vi.fn();
    render(
      <ViewerToolbar
        opacity={0.5}
        visualization="materials"
        sectionEnabled
        sectionAxis="x"
        sectionOffset={2}
        explodeFactor={0.2}
        metricsAvailable={false}
        cameraDirty={false}
        onOpacity={onOpacity}
        onVisualization={vi.fn()}
        onToggleSection={onToggleSection}
        onSectionAxis={onSectionAxis}
        onSectionOffset={onSectionOffset}
        onExplode={onExplode}
        onResetCamera={vi.fn()}
        onResetTools={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: "Surface" })).toBeDisabled();
    await user.click(screen.getByText("Display"));
    const ranges = screen.getAllByRole("slider");
    fireEvent.change(ranges[0] as HTMLInputElement, { target: { value: "0.75" } });
    fireEvent.change(ranges[1] as HTMLInputElement, { target: { value: "0.6" } });
    await user.click(screen.getByText("Section"));
    await user.click(screen.getByRole("button", { name: "Disable plane" }));
    await user.selectOptions(screen.getByRole("combobox"), "z");
    fireEvent.change(screen.getAllByRole("slider")[2] as HTMLInputElement, {
      target: { value: "4.5" },
    });
    expect(onOpacity).toHaveBeenCalled();
    expect(onExplode).toHaveBeenCalledWith(0.6);
    expect(onToggleSection).toHaveBeenCalledOnce();
    expect(onSectionAxis).toHaveBeenCalledWith("z");
    expect(onSectionOffset).toHaveBeenCalledWith(4.5);
  });
});
