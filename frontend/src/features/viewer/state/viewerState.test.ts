import { describe, expect, it } from "vitest";

import {
  initialViewerState,
  viewerReducer,
} from "@/features/viewer/state/viewerState";

describe("viewerReducer", () => {
  it("initializes deterministic unique storeys for a new model", () => {
    const state = viewerReducer(
      { ...initialViewerState, selectedGlobalId: "old" },
      { type: "modelReady", storeyIds: ["level-b", "level-a", "level-b"] },
    );

    expect(state.allStoreys).toEqual(["level-a", "level-b"]);
    expect(state.visibleStoreys).toEqual(["level-a", "level-b"]);
    expect(state.selectedGlobalId).toBeNull();
    expect(state.modelEpoch).toBe(1);
  });

  it("toggles storeys and clears stale selection", () => {
    const ready = {
      ...initialViewerState,
      allStoreys: ["a", "b"],
      visibleStoreys: ["a", "b"],
      selectedGlobalId: "wall",
    };
    const hidden = viewerReducer(ready, { type: "toggleStorey", storeyId: "b" });
    expect(hidden.visibleStoreys).toEqual(["a"]);
    expect(hidden.selectedGlobalId).toBeNull();
    expect(viewerReducer(hidden, { type: "toggleStorey", storeyId: "b" }).visibleStoreys).toEqual([
      "a",
      "b",
    ]);
  });

  it("supports selection, visibility commands and theme", () => {
    let state = {
      ...initialViewerState,
      allStoreys: ["a", "b"],
      visibleStoreys: ["a"],
    };
    state = viewerReducer(state, { type: "select", globalId: "door" });
    expect(state.selectedGlobalId).toBe("door");
    state = viewerReducer(state, { type: "hideAllStoreys" });
    expect(state.visibleStoreys).toEqual([]);
    expect(state.selectedGlobalId).toBeNull();
    state = viewerReducer(state, { type: "showAllStoreys" });
    expect(state.visibleStoreys).toEqual(["a", "b"]);
    state = viewerReducer(state, { type: "setTheme", value: "light" });
    expect(state.theme).toBe("light");
  });

  it("clamps display controls and updates section tools", () => {
    let state = viewerReducer(initialViewerState, { type: "setOpacity", value: 4 });
    expect(state.opacity).toBe(1);
    state = viewerReducer(state, { type: "setOpacity", value: 0 });
    expect(state.opacity).toBe(0.15);
    state = viewerReducer(state, { type: "setExplodeFactor", value: 2 });
    expect(state.explodeFactor).toBe(1);
    state = viewerReducer(state, { type: "setVisualization", value: "quality" });
    state = viewerReducer(state, { type: "toggleSection" });
    state = viewerReducer(state, { type: "setSectionAxis", value: "z" });
    state = viewerReducer(state, { type: "setSectionOffset", value: 7.5 });
    expect(state).toMatchObject({
      visualization: "quality",
      sectionEnabled: true,
      sectionAxis: "z",
      sectionOffset: 7.5,
    });
  });

  it("resets tools without changing the theme or indexed model", () => {
    const state = viewerReducer(
      {
        ...initialViewerState,
        allStoreys: ["ground"],
        visibleStoreys: [],
        opacity: 0.4,
        explodeFactor: 0.8,
        sectionEnabled: true,
        visualization: "surface",
        theme: "light",
      },
      { type: "resetTools" },
    );
    expect(state).toMatchObject({
      visibleStoreys: ["ground"],
      opacity: 1,
      explodeFactor: 0,
      sectionEnabled: false,
      visualization: "materials",
      theme: "light",
    });
  });
});
