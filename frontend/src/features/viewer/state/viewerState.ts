import type {
  SectionAxis,
  ThemeMode,
  VisualizationMode,
} from "@/features/viewer/contracts";

export interface ViewerState {
  selectedGlobalId: string | null;
  visibleStoreys: string[];
  allStoreys: string[];
  opacity: number;
  visualization: VisualizationMode;
  sectionEnabled: boolean;
  sectionAxis: SectionAxis;
  sectionOffset: number;
  explodeFactor: number;
  theme: ThemeMode;
  modelEpoch: number;
}

export type ViewerAction =
  | { type: "modelReady"; storeyIds: string[] }
  | { type: "select"; globalId: string | null }
  | { type: "toggleStorey"; storeyId: string }
  | { type: "showAllStoreys" }
  | { type: "hideAllStoreys" }
  | { type: "setOpacity"; value: number }
  | { type: "setVisualization"; value: VisualizationMode }
  | { type: "toggleSection" }
  | { type: "setSectionAxis"; value: SectionAxis }
  | { type: "setSectionOffset"; value: number }
  | { type: "setExplodeFactor"; value: number }
  | { type: "setTheme"; value: ThemeMode }
  | { type: "resetTools" };

export const initialViewerState: ViewerState = {
  selectedGlobalId: null,
  visibleStoreys: [],
  allStoreys: [],
  opacity: 1,
  visualization: "materials",
  sectionEnabled: false,
  sectionAxis: "y",
  sectionOffset: 0,
  explodeFactor: 0,
  theme: "dark",
  modelEpoch: 0,
};

export function viewerReducer(state: ViewerState, action: ViewerAction): ViewerState {
  switch (action.type) {
    case "modelReady": {
      const storeyIds = [...new Set(action.storeyIds)].sort();
      return {
        ...state,
        selectedGlobalId: null,
        allStoreys: storeyIds,
        visibleStoreys: storeyIds,
        modelEpoch: state.modelEpoch + 1,
      };
    }
    case "select":
      return { ...state, selectedGlobalId: action.globalId };
    case "toggleStorey": {
      const visible = state.visibleStoreys.includes(action.storeyId)
        ? state.visibleStoreys.filter((id) => id !== action.storeyId)
        : [...state.visibleStoreys, action.storeyId].sort();
      return { ...state, visibleStoreys: visible, selectedGlobalId: null };
    }
    case "showAllStoreys":
      return { ...state, visibleStoreys: state.allStoreys };
    case "hideAllStoreys":
      return { ...state, visibleStoreys: [], selectedGlobalId: null };
    case "setOpacity":
      return { ...state, opacity: Math.min(1, Math.max(0.15, action.value)) };
    case "setVisualization":
      return { ...state, visualization: action.value };
    case "toggleSection":
      return { ...state, sectionEnabled: !state.sectionEnabled };
    case "setSectionAxis":
      return { ...state, sectionAxis: action.value };
    case "setSectionOffset":
      return { ...state, sectionOffset: action.value };
    case "setExplodeFactor":
      return { ...state, explodeFactor: Math.min(1, Math.max(0, action.value)) };
    case "setTheme":
      return { ...state, theme: action.value };
    case "resetTools":
      return {
        ...state,
        opacity: 1,
        visualization: "materials",
        sectionEnabled: false,
        sectionAxis: "y",
        sectionOffset: 0,
        explodeFactor: 0,
        visibleStoreys: state.allStoreys,
      };
  }
}
