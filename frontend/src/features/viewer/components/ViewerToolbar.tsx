"use client";

import { BetweenHorizontalStart, RotateCcw, Scissors, SlidersHorizontal } from "lucide-react";

import type {
  SectionAxis,
  VisualizationMode,
} from "@/features/viewer/contracts";

interface ViewerToolbarProps {
  opacity: number;
  visualization: VisualizationMode;
  sectionEnabled: boolean;
  sectionAxis: SectionAxis;
  sectionOffset: number;
  explodeFactor: number;
  metricsAvailable: boolean;
  cameraDirty: boolean;
  onOpacity: (value: number) => void;
  onVisualization: (value: VisualizationMode) => void;
  onToggleSection: () => void;
  onSectionAxis: (value: SectionAxis) => void;
  onSectionOffset: (value: number) => void;
  onExplode: (value: number) => void;
  onResetCamera: () => void;
  onResetTools: () => void;
}

const MODES: Array<{ id: VisualizationMode; label: string }> = [
  { id: "materials", label: "Materials" },
  { id: "surface", label: "Surface" },
  { id: "volume", label: "Volume" },
  { id: "quality", label: "Quality" },
];

export function ViewerToolbar(props: ViewerToolbarProps): React.ReactNode {
  return (
    <div className="viewer-toolbar" aria-label="Viewer tools">
      <div className="mode-switcher" aria-label="Visualization mode">
        {MODES.map((mode) => (
          <button
            type="button"
            key={mode.id}
            aria-pressed={props.visualization === mode.id}
            disabled={mode.id !== "materials" && !props.metricsAvailable}
            onClick={() => props.onVisualization(mode.id)}
          >
            {mode.label}
          </button>
        ))}
      </div>

      <details className="tool-popover">
        <summary aria-label="Display controls">
          <SlidersHorizontal size={17} aria-hidden="true" /> Display
        </summary>
        <div className="tool-popover-body">
          <label>
            <span>Object opacity</span>
            <output>{Math.round(props.opacity * 100)}%</output>
            <input
              type="range"
              min="0.15"
              max="1"
              step="0.05"
              value={props.opacity}
              onChange={(event) => props.onOpacity(Number(event.target.value))}
            />
          </label>
          <label>
            <span><BetweenHorizontalStart size={14} aria-hidden="true" /> Exploded view</span>
            <output>{Math.round(props.explodeFactor * 100)}%</output>
            <input
              type="range"
              min="0"
              max="1"
              step="0.05"
              value={props.explodeFactor}
              onChange={(event) => props.onExplode(Number(event.target.value))}
            />
          </label>
        </div>
      </details>

      <details className="tool-popover">
        <summary aria-label="Section plane controls">
          <Scissors size={17} aria-hidden="true" /> Section
          <span className={props.sectionEnabled ? "active-indicator" : ""} />
        </summary>
        <div className="tool-popover-body section-controls">
          <button type="button" aria-pressed={props.sectionEnabled} onClick={props.onToggleSection}>
            {props.sectionEnabled ? "Disable plane" : "Enable plane"}
          </button>
          <label>
            <span>Axis</span>
            <select
              value={props.sectionAxis}
              onChange={(event) => props.onSectionAxis(event.target.value as SectionAxis)}
            >
              <option value="x">X · East/West</option>
              <option value="y">Y · Elevation</option>
              <option value="z">Z · North/South</option>
            </select>
          </label>
          <label>
            <span>Plane offset</span>
            <output>{props.sectionOffset.toFixed(1)} m</output>
            <input
              type="range"
              min="-20"
              max="20"
              step="0.25"
              value={props.sectionOffset}
              disabled={!props.sectionEnabled}
              onChange={(event) => props.onSectionOffset(Number(event.target.value))}
            />
          </label>
        </div>
      </details>

      <div className="toolbar-spacer" />
      <button type="button" className="toolbar-action" onClick={props.onResetTools}>
        Reset tools
      </button>
      <button
        type="button"
        className="toolbar-action"
        disabled={!props.cameraDirty}
        onClick={props.onResetCamera}
      >
        <RotateCcw size={15} aria-hidden="true" /> Reset view
      </button>
    </div>
  );
}
