"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Box,
  Building2,
  ChevronRight,
  Layers3,
  LoaderCircle,
  Moon,
  PanelLeft,
  PanelRight,
  RotateCw,
  Sun,
  X,
} from "lucide-react";
import {
  type FormEvent,
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useState,
} from "react";

import { InspectorPanel } from "@/features/viewer/components/InspectorPanel";
import { ModelNavigator } from "@/features/viewer/components/ModelNavigator";
import { ViewerToolbar } from "@/features/viewer/components/ViewerToolbar";
import type { ElementMeshReport } from "@/features/viewer/contracts";
import { useModelBundle } from "@/features/viewer/hooks/useModelBundle";
import type {
  SceneManifest,
  SceneManifestElement,
} from "@/features/viewer/scene/BimViewport";
import {
  initialViewerState,
  viewerReducer,
} from "@/features/viewer/state/viewerState";

const BimViewport = dynamic(
  () => import("@/features/viewer/scene/BimViewport").then((module) => module.BimViewport),
  {
    ssr: false,
    loading: () => (
      <div className="viewport-placeholder" aria-label="Loading 3D renderer">
        <LoaderCircle className="spin" aria-hidden="true" />
        <span>STARTING RENDERER</span>
      </div>
    ),
  },
);

type MobilePanel = "model" | "inspector" | null;

interface ViewerApplicationProps {
  initialRevisionId: string | null;
}

function metricMap(reports: ElementMeshReport[]): Map<string, ElementMeshReport> {
  return new Map(reports.map((report) => [report.global_id, report]));
}

function revisionLabel(revisionNumber: number | undefined): string {
  return revisionNumber === undefined ? "REFERENCE" : `REV ${revisionNumber}`;
}

export function ViewerApplication({
  initialRevisionId,
}: ViewerApplicationProps): React.ReactNode {
  const router = useRouter();
  const bundleState = useModelBundle(initialRevisionId);
  const [viewer, dispatch] = useReducer(viewerReducer, initialViewerState);
  const [manifest, setManifest] = useState<SceneManifest | null>(null);
  const [revisionInput, setRevisionInput] = useState(initialRevisionId ?? "");
  const [sceneError, setSceneError] = useState<string | null>(null);
  const [cameraDirty, setCameraDirty] = useState(false);
  const [cameraResetToken, setCameraResetToken] = useState(0);
  const [mobilePanel, setMobilePanel] = useState<MobilePanel>(null);

  const bundle = bundleState.bundle;
  const metrics = useMemo(
    () => metricMap(bundle?.meshReport?.elements ?? []),
    [bundle?.meshReport?.elements],
  );
  const selectedElement: SceneManifestElement | null = useMemo(
    () =>
      manifest?.elements.find((element) => element.globalId === viewer.selectedGlobalId) ?? null,
    [manifest, viewer.selectedGlobalId],
  );
  const selectedReport =
    (viewer.selectedGlobalId === null ? null : metrics.get(viewer.selectedGlobalId)) ?? null;

  useEffect(() => {
    const stored = window.localStorage.getItem("structura-theme");
    const theme =
      stored === "dark" || stored === "light"
        ? stored
        : window.matchMedia("(prefers-color-scheme: light)").matches
          ? "light"
          : "dark";
    dispatch({ type: "setTheme", value: theme });
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = viewer.theme;
    window.localStorage.setItem("structura-theme", viewer.theme);
  }, [viewer.theme]);

  const handleManifest = useCallback((nextManifest: SceneManifest): void => {
    setManifest(nextManifest);
    dispatch({
      type: "modelReady",
      storeyIds: nextManifest.storeys.map((storey) => storey.id),
    });
  }, []);

  const submitRevision = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const revisionId = revisionInput.trim();
    router.push(revisionId ? `/?revision=${encodeURIComponent(revisionId)}` : "/");
  };

  const resetCamera = (): void => {
    setCameraResetToken((token) => token + 1);
    setCameraDirty(false);
  };

  const toggleTheme = (): void => {
    dispatch({ type: "setTheme", value: viewer.theme === "dark" ? "light" : "dark" });
  };

  const closeMobilePanel = (): void => setMobilePanel(null);
  const sourceLabel = bundle?.label ?? "No model loaded";
  const allStoreysHidden = manifest !== null && viewer.visibleStoreys.length === 0;
  const hasRenderableModel = bundleState.status === "ready" && bundle !== null;

  return (
    <main className="viewer-shell">
      <header className="app-header">
        <Link className="brand" href="/" aria-label="STRUCTURA AI viewer home">
          <span className="brand-mark" aria-hidden="true"><Building2 size={19} /></span>
          <span><strong>STRUCTURA</strong><em>AI</em></span>
          <small>MODEL INSPECTOR</small>
        </Link>

        <form className="revision-loader" onSubmit={submitRevision}>
          <label htmlFor="revision-id">Revision UUID</label>
          <input
            id="revision-id"
            value={revisionInput}
            placeholder="Reference model"
            spellCheck="false"
            autoComplete="off"
            onChange={(event) => setRevisionInput(event.target.value)}
          />
          <button type="submit">Load</button>
        </form>

        <div className="header-actions">
          <span className="service-state"><i aria-hidden="true" /> VIEWER ONLINE</span>
          <button type="button" className="icon-button" onClick={toggleTheme} aria-label={`Use ${viewer.theme === "dark" ? "light" : "dark"} theme`}>
            {viewer.theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
          </button>
        </div>
      </header>

      <div className="model-ribbon" aria-label="Current model">
        <span className="ribbon-state">{revisionLabel(bundle?.revision?.revision_number)}</span>
        <ChevronRight size={13} aria-hidden="true" />
        <strong title={sourceLabel}>{sourceLabel}</strong>
        <span>{bundle?.revision?.ifc_schema ?? bundle?.meshReport?.schema ?? "IFC4"}</span>
        <span>WORLD COORDINATES</span>
        <span>SI · METRES</span>
      </div>

      <div className="mobile-panel-bar">
        <button type="button" onClick={() => setMobilePanel("model")} aria-expanded={mobilePanel === "model"}>
          <PanelLeft size={16} /> Model
        </button>
        <span>{manifest?.elements.length ?? 0} IFC elements</span>
        <button type="button" onClick={() => setMobilePanel("inspector")} aria-expanded={mobilePanel === "inspector"}>
          Evidence <PanelRight size={16} />
        </button>
      </div>

      <div className="viewer-workspace" data-mobile-panel={mobilePanel ?? "none"}>
        <div className="mobile-scrim" aria-hidden="true" onClick={closeMobilePanel} />
        <div className="navigator-column">
          <button className="mobile-close" type="button" onClick={closeMobilePanel} aria-label="Close model navigator"><X size={18} /></button>
          <ModelNavigator
            manifest={manifest}
            visibleStoreys={viewer.visibleStoreys}
            selectedGlobalId={viewer.selectedGlobalId}
            onToggleStorey={(storeyId) => dispatch({ type: "toggleStorey", storeyId })}
            onShowAll={() => dispatch({ type: "showAllStoreys" })}
            onHideAll={() => dispatch({ type: "hideAllStoreys" })}
            onSelect={(globalId) => {
              dispatch({ type: "select", globalId });
              closeMobilePanel();
            }}
          />
        </div>

        <section className="viewport-region" aria-label="3D model workspace">
          <ViewerToolbar
            opacity={viewer.opacity}
            visualization={viewer.visualization}
            sectionEnabled={viewer.sectionEnabled}
            sectionAxis={viewer.sectionAxis}
            sectionOffset={viewer.sectionOffset}
            explodeFactor={viewer.explodeFactor}
            metricsAvailable={metrics.size > 0}
            cameraDirty={cameraDirty}
            onOpacity={(value) => dispatch({ type: "setOpacity", value })}
            onVisualization={(value) => dispatch({ type: "setVisualization", value })}
            onToggleSection={() => dispatch({ type: "toggleSection" })}
            onSectionAxis={(value) => dispatch({ type: "setSectionAxis", value })}
            onSectionOffset={(value) => dispatch({ type: "setSectionOffset", value })}
            onExplode={(value) => dispatch({ type: "setExplodeFactor", value })}
            onResetCamera={resetCamera}
            onResetTools={() => dispatch({ type: "resetTools" })}
          />

          <div className="viewport-stage">
            {bundleState.status === "loading" ? (
              <div className="model-state" aria-live="polite">
                <LoaderCircle className="spin" size={28} aria-hidden="true" />
                <strong>Preparing federated model</strong>
                <p>Loading geometry, IFC identity and mesh evidence.</p>
              </div>
            ) : null}

            {bundleState.status === "error" ? (
              <div className="model-state model-error" role="alert">
                <AlertTriangle size={29} aria-hidden="true" />
                <strong>Model unavailable</strong>
                <p>{bundleState.error?.message}</p>
                <div>
                  <button type="button" onClick={bundleState.retry}><RotateCw size={15} /> Retry</button>
                  <button type="button" onClick={() => router.push("/")}>Open reference</button>
                </div>
                {bundleState.error?.requestId ? <code>Request {bundleState.error.requestId}</code> : null}
              </div>
            ) : null}

            {hasRenderableModel ? (
              <BimViewport
                modelUrl={bundle.modelUrl}
                metrics={metrics}
                visibleStoreys={viewer.visibleStoreys}
                selectedGlobalId={viewer.selectedGlobalId}
                opacity={viewer.opacity}
                visualization={viewer.visualization}
                sectionEnabled={viewer.sectionEnabled}
                sectionAxis={viewer.sectionAxis}
                sectionOffset={viewer.sectionOffset}
                explodeFactor={viewer.explodeFactor}
                theme={viewer.theme}
                resetToken={cameraResetToken}
                onManifest={handleManifest}
                onSelect={(globalId) => dispatch({ type: "select", globalId })}
                onCameraDirty={() => setCameraDirty(true)}
                onError={setSceneError}
              />
            ) : null}

            {allStoreysHidden ? (
              <div className="viewport-notice">
                <Layers3 size={17} aria-hidden="true" /> All storeys are hidden.
                <button type="button" onClick={() => dispatch({ type: "showAllStoreys" })}>Show model</button>
              </div>
            ) : null}
            {bundle?.warning ? <div className="viewport-warning"><AlertTriangle size={15} /> {bundle.warning}</div> : null}
            {sceneError ? <div className="viewport-warning viewport-failure" role="alert"><AlertTriangle size={15} /> {sceneError}</div> : null}
            <div className="axis-compass" aria-hidden="true"><i>Z</i><b>Y</b><span>X</span></div>
          </div>
        </section>

        <div className="inspector-column">
          <button className="mobile-close" type="button" onClick={closeMobilePanel} aria-label="Close evidence inspector"><X size={18} /></button>
          <InspectorPanel
            element={selectedElement}
            report={selectedReport}
            modelReport={bundle?.meshReport ?? null}
            sourceLabel={sourceLabel}
          />
        </div>
      </div>

      <footer className="status-strip" aria-label="Viewer status">
        <span><i className={manifest ? "status-ok" : "status-wait"} aria-hidden="true" /> {manifest ? "MODEL INDEXED" : "WAITING FOR MODEL"}</span>
        <span><Box size={13} aria-hidden="true" /> {manifest?.elements.length ?? 0} ELEMENTS</span>
        <span>{bundle?.meshReport?.statistics.total_triangles.toLocaleString() ?? 0} TRIANGLES</span>
        <span>{manifest?.storeys.length ?? 0} STOREYS</span>
        <span className="status-mode">MODE · {viewer.visualization.toUpperCase()}</span>
        <span className="status-hint">LEFT DRAG ORBIT · RIGHT DRAG PAN · SCROLL ZOOM</span>
      </footer>
    </main>
  );
}
