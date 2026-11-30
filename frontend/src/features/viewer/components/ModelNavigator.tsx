"use client";

import { Eye, EyeOff, Layers3, Search } from "lucide-react";
import { useMemo, useState } from "react";

import type { SceneManifest } from "@/features/viewer/scene/BimViewport";

interface ModelNavigatorProps {
  manifest: SceneManifest | null;
  visibleStoreys: string[];
  selectedGlobalId: string | null;
  onToggleStorey: (storeyId: string) => void;
  onShowAll: () => void;
  onHideAll: () => void;
  onSelect: (globalId: string) => void;
}

export function ModelNavigator({
  manifest,
  visibleStoreys,
  selectedGlobalId,
  onToggleStorey,
  onShowAll,
  onHideAll,
  onSelect,
}: ModelNavigatorProps): React.ReactNode {
  const [query, setQuery] = useState("");
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const elements = useMemo(
    () =>
      (manifest?.elements ?? []).filter((element) => {
        if (!visibleStoreys.includes(element.storeyId)) return false;
        if (!normalizedQuery) return true;
        return [element.name, element.ifcClass, element.globalId]
          .filter((value): value is string => value !== null)
          .some((value) => value.toLocaleLowerCase().includes(normalizedQuery));
      }),
    [manifest, normalizedQuery, visibleStoreys],
  );

  return (
    <aside className="model-navigator" aria-label="Model navigator">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">MODEL INDEX</span>
          <h2>Spatial tree</h2>
        </div>
        <span className="count-badge">{manifest?.elements.length ?? 0}</span>
      </div>

      <fieldset className="storey-filter">
        <legend>
          <Layers3 size={15} aria-hidden="true" /> Storeys
        </legend>
        <div className="filter-actions">
          <button type="button" onClick={onShowAll}>
            <Eye size={14} aria-hidden="true" /> Show all
          </button>
          <button type="button" onClick={onHideAll}>
            <EyeOff size={14} aria-hidden="true" /> Hide all
          </button>
        </div>
        <div className="storey-list">
          {(manifest?.storeys ?? []).map((storey) => (
            <label key={storey.id} className="storey-row">
              <input
                type="checkbox"
                checked={visibleStoreys.includes(storey.id)}
                onChange={() => onToggleStorey(storey.id)}
              />
              <span className="storey-check" aria-hidden="true" />
              <span className="storey-name">{storey.name}</span>
              <span className="storey-count">{storey.elementCount}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="element-search">
        <Search size={15} aria-hidden="true" />
        <label htmlFor="element-search" className="sr-only">
          Search IFC elements
        </label>
        <input
          id="element-search"
          type="search"
          placeholder="Name, class, GlobalId"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <span>{elements.length}</span>
      </div>

      <div className="element-list" aria-label="IFC elements">
        {elements.map((element) => (
          <button
            type="button"
            key={element.globalId}
            className="element-row"
            aria-pressed={selectedGlobalId === element.globalId}
            onClick={() => onSelect(element.globalId)}
          >
            <span className="element-class">{element.ifcClass.replace(/^Ifc/, "")}</span>
            <span className="element-copy">
              <strong>{element.name || "Unnamed element"}</strong>
              <code>{element.globalId}</code>
            </span>
          </button>
        ))}
        {manifest !== null && elements.length === 0 ? (
          <p className="panel-empty">No visible element matches this filter.</p>
        ) : null}
      </div>
    </aside>
  );
}
