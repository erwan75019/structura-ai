import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ViewerApplication } from "@/features/viewer/components/ViewerApplication";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  retry: vi.fn(),
  useModelBundle: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push }),
}));

vi.mock("next/link", () => ({
  default: ({ children, ...props }: React.AnchorHTMLAttributes<HTMLAnchorElement>) => (
    <a {...props}>{children}</a>
  ),
}));

vi.mock("next/dynamic", () => ({
  default: () =>
    function MockViewport(props: {
      onManifest: (manifest: unknown) => void;
      onSelect: (globalId: string) => void;
      onCameraDirty: () => void;
      onError: (message: string) => void;
    }) {
      return (
        <div data-testid="mock-viewport">
          <button
            type="button"
            onClick={() =>
              props.onManifest({
                storeys: [{ id: "ground", name: "Ground", elementCount: 1 }],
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
                ],
              })
            }
          >
            Index model
          </button>
          <button type="button" onClick={() => props.onSelect("wall-id")}>Pick wall</button>
          <button type="button" onClick={props.onCameraDirty}>Move camera</button>
          <button type="button" onClick={() => props.onError("Scene failed")}>Fail scene</button>
        </div>
      );
    },
}));

vi.mock("@/features/viewer/hooks/useModelBundle", () => ({
  useModelBundle: mocks.useModelBundle,
}));

const readyBundle = {
  status: "ready",
  bundle: {
    modelUrl: "/models/model.glb",
    meshReport: {
      source: "model.ifc",
      schema: "IFC4",
      statistics: {
        analyzed_elements: 1,
        total_triangles: 12,
        total_surface_area_m2: 6,
        watertight_elements: 1,
        reliable_volume_elements: 1,
        reliable_volume_sum_m3: 1,
        mesh_failed_elements: 0,
      },
      elements: [
        {
          entity_id: 10,
          global_id: "wall-id",
          name: "External wall",
          ifc_class: "IfcWall",
          predefined_type: "STANDARD",
          storey: { global_id: "ground", name: "Ground" },
          metrics: {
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
          },
        },
      ],
      geometry_issues: [],
      mesh_issues: [],
    },
    revision: null,
    label: "Reference model",
    warning: null,
    requestId: null,
    release: null,
  },
  error: null,
  retry: mocks.retry,
};

describe("ViewerApplication", () => {
  beforeEach(() => {
    mocks.push.mockReset();
    mocks.retry.mockReset();
    mocks.useModelBundle.mockReset();
    window.localStorage.clear();
  });

  it("renders the inspection workspace and indexes viewport metadata", async () => {
    const user = userEvent.setup();
    mocks.useModelBundle.mockReturnValue(readyBundle);
    render(<ViewerApplication initialRevisionId={null} />);
    expect(screen.getAllByText("Reference model")).toHaveLength(2);
    expect(screen.getByTestId("mock-viewport")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Index model" }));
    expect(screen.getByText("MODEL INDEXED")).toBeVisible();
    expect(screen.getByText("External wall")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /External wall/ }));
    await user.click(screen.getByRole("button", { name: "Pick wall" }));
    expect(screen.getAllByText("wall-id")).toHaveLength(2);
  });

  it("navigates to a revision and changes the persisted theme", async () => {
    const user = userEvent.setup();
    mocks.useModelBundle.mockReturnValue(readyBundle);
    render(<ViewerApplication initialRevisionId={null} />);
    await user.type(screen.getByLabelText("Revision UUID"), "revision id");
    await user.click(screen.getByRole("button", { name: "Load" }));
    expect(mocks.push).toHaveBeenCalledWith("/?revision=revision%20id");
    await user.click(screen.getByRole("button", { name: "Use light theme" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(window.localStorage.getItem("structura-theme")).toBe("light");
  });

  it("presents a safe retryable model error", async () => {
    const user = userEvent.setup();
    mocks.useModelBundle.mockReturnValue({
      status: "error",
      bundle: null,
      error: { code: "upstream_unavailable", message: "STRUCTURA API is unavailable", requestId: "req-2" },
      retry: mocks.retry,
    });
    render(<ViewerApplication initialRevisionId="d9428888-122b-4a35-9ba0-7a5f71be0746" />);
    expect(screen.getByRole("alert")).toHaveTextContent("STRUCTURA API is unavailable");
    expect(screen.getByText("Request req-2")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Retry/ }));
    await user.click(screen.getByRole("button", { name: "Open reference" }));
    expect(mocks.retry).toHaveBeenCalledOnce();
    expect(mocks.push).toHaveBeenCalledWith("/");
  });

  it("keeps loading and partial-analysis states explicit", () => {
    mocks.useModelBundle.mockReturnValue({ status: "loading", bundle: null, error: null, retry: mocks.retry });
    const { rerender } = render(<ViewerApplication initialRevisionId={null} />);
    expect(screen.getByText("Preparing federated model")).toBeVisible();
    mocks.useModelBundle.mockReturnValue({
      ...readyBundle,
      bundle: { ...readyBundle.bundle, warning: "Mesh evidence unavailable" },
    });
    rerender(<ViewerApplication initialRevisionId={null} />);
    expect(screen.getByText("Mesh evidence unavailable")).toBeVisible();
  });

  it("opens responsive panels and forwards display controls", async () => {
    const user = userEvent.setup();
    mocks.useModelBundle.mockReturnValue(readyBundle);
    const { container } = render(<ViewerApplication initialRevisionId={null} />);
    await user.click(screen.getByRole("button", { name: "Model" }));
    expect(container.querySelector(".viewer-workspace")).toHaveAttribute("data-mobile-panel", "model");
    await user.click(screen.getByRole("button", { name: "Close model navigator" }));
    await user.click(screen.getByRole("button", { name: "Evidence" }));
    expect(container.querySelector(".viewer-workspace")).toHaveAttribute("data-mobile-panel", "inspector");
    await user.click(screen.getByRole("button", { name: "Close evidence inspector" }));
    await user.click(screen.getByRole("button", { name: "Index model" }));
    await user.click(screen.getByRole("checkbox", { name: /Ground/ }));
    expect(screen.getByText("All storeys are hidden.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Show model" }));
    await user.click(screen.getByRole("button", { name: /Hide all/ }));
    expect(screen.getByText("All storeys are hidden.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Show all/ }));
    await user.click(screen.getByRole("button", { name: /Hide all/ }));
    await user.click(screen.getByRole("button", { name: "Show model" }));
    await user.click(screen.getByRole("button", { name: "Quality" }));
    expect(screen.getByText("MODE · QUALITY")).toBeVisible();
    await user.click(screen.getByText("Display"));
    let sliders = screen.getAllByRole("slider");
    const opacity = sliders[0] as HTMLInputElement;
    fireEvent.change(opacity, { target: { value: "0.55" } });
    expect(opacity.value).toBe("0.55");
    fireEvent.change(sliders[1] as HTMLInputElement, { target: { value: "0.4" } });
    await user.click(screen.getByText("Section"));
    await user.click(screen.getByRole("button", { name: "Enable plane" }));
    await user.selectOptions(screen.getByRole("combobox"), "z");
    sliders = screen.getAllByRole("slider");
    fireEvent.change(sliders[2] as HTMLInputElement, { target: { value: "3" } });
    await user.click(screen.getByRole("button", { name: "Move camera" }));
    await user.click(screen.getByRole("button", { name: /Reset view/ }));
    await user.click(screen.getByRole("button", { name: "Reset tools" }));
    await user.click(screen.getByRole("button", { name: "Fail scene" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Scene failed");
  });
});
