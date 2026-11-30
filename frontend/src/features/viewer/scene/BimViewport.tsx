"use client";

/* eslint-disable react-hooks/immutability -- Three.js scene graphs are mutable rendering resources. */

import { Bounds, Grid, Html, OrbitControls, useBounds, useGLTF } from "@react-three/drei";
import { Canvas, type ThreeEvent } from "@react-three/fiber";
import { Component, Suspense, useEffect, useMemo } from "react";
import * as THREE from "three";

import type {
  ElementMeshReport,
  SectionAxis,
  ThemeMode,
  VisualizationMode,
} from "@/features/viewer/contracts";
import {
  elementAppearance,
  metricRange,
} from "@/features/viewer/scene/appearance";
import {
  buildSceneIndex,
  findElementMetadata,
  type SceneIndex,
} from "@/features/viewer/scene/sceneIndex";

export interface SceneManifestElement {
  globalId: string;
  entityId: number;
  ifcClass: string;
  name: string | null;
  predefinedType: string | null;
  storeyId: string;
  materialIssue: string | null;
}

export interface SceneManifestStorey {
  id: string;
  name: string;
  elementCount: number;
}

export interface SceneManifest {
  elements: SceneManifestElement[];
  storeys: SceneManifestStorey[];
}

interface BimViewportProps {
  modelUrl: string;
  metrics: Map<string, ElementMeshReport>;
  visibleStoreys: string[];
  selectedGlobalId: string | null;
  opacity: number;
  visualization: VisualizationMode;
  sectionEnabled: boolean;
  sectionAxis: SectionAxis;
  sectionOffset: number;
  explodeFactor: number;
  theme: ThemeMode;
  resetToken: number;
  onManifest: (manifest: SceneManifest) => void;
  onSelect: (globalId: string | null) => void;
  onCameraDirty: () => void;
  onError: (message: string) => void;
}

interface BoundaryProps {
  children: React.ReactNode;
  onError: (message: string) => void;
}

interface BoundaryState {
  failed: boolean;
}

class SceneErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  override state: BoundaryState = { failed: false };

  static getDerivedStateFromError(): BoundaryState {
    return { failed: true };
  }

  override componentDidCatch(error: Error): void {
    this.props.onError(error.message || "The GLB scene could not be prepared");
  }

  override render(): React.ReactNode {
    return this.state.failed ? null : this.props.children;
  }
}

function sceneManifest(index: SceneIndex): SceneManifest {
  return {
    elements: [...index.elements.values()]
      .map(({ metadata, storeyId }) => ({
        globalId: metadata.ifcGlobalId,
        entityId: metadata.entityId,
        ifcClass: metadata.ifcClass,
        name: metadata.name,
        predefinedType: metadata.predefinedType,
        storeyId,
        materialIssue: metadata.materialIssue,
      }))
      .sort((left, right) => left.entityId - right.entityId),
    storeys: [...index.storeys.values()]
      .map((storey) => ({
        id: storey.id,
        name: storey.name,
        elementCount: storey.elementIds.length,
      }))
      .sort((left, right) => left.name.localeCompare(right.name)),
  };
}

function cloneScene(source: THREE.Group): THREE.Group {
  const clone = source.clone(true);
  clone.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return;
    object.material = Array.isArray(object.material)
      ? object.material.map((material) => material.clone())
      : object.material.clone();
  });
  return clone;
}

function disposeClonedMaterials(scene: THREE.Object3D): void {
  scene.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return;
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of materials) material.dispose();
  });
}

function sectionPlane(axis: SectionAxis, offset: number): THREE.Plane {
  const normal = new THREE.Vector3(
    axis === "x" ? -1 : 0,
    axis === "y" ? -1 : 0,
    axis === "z" ? -1 : 0,
  );
  return new THREE.Plane(normal, offset);
}

function CameraReset({ token }: { token: number }): null {
  const bounds = useBounds();
  useEffect(() => {
    bounds.refresh().clip().fit();
  }, [bounds, token]);
  return null;
}

type ModelProps = Omit<
  BimViewportProps,
  "theme" | "resetToken" | "onCameraDirty" | "onError"
>;

function BimModel({
  modelUrl,
  metrics,
  visibleStoreys,
  selectedGlobalId,
  opacity,
  visualization,
  sectionEnabled,
  sectionAxis,
  sectionOffset,
  explodeFactor,
  onManifest,
  onSelect,
}: ModelProps): React.ReactNode {
  const gltf = useGLTF(modelUrl);
  const scene = useMemo(() => cloneScene(gltf.scene), [gltf.scene]);
  const index = useMemo(() => buildSceneIndex(scene), [scene]);
  const materialColors = useMemo(() => {
    const colors = new Map<THREE.Material, THREE.Color | null>();
    scene.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      for (const material of materials) {
        colors.set(
          material,
          "color" in material && material.color instanceof THREE.Color
            ? material.color.clone()
            : null,
        );
      }
    });
    return colors;
  }, [scene]);

  useEffect(() => {
    onManifest(sceneManifest(index));
    return () => disposeClonedMaterials(scene);
  }, [index, onManifest, scene]);

  useEffect(() => {
    const visible = new Set(visibleStoreys);
    const values = [...metrics.values()].map((report) =>
      visualization === "volume" ? report.metrics.volume_m3 : report.metrics.surface_area_m2,
    );
    const range = metricRange(values);
    const plane = sectionEnabled ? sectionPlane(sectionAxis, sectionOffset) : null;

    for (const storey of index.storeys.values()) {
      if (storey.root !== null && storey.originalPosition !== null) {
        storey.root.position.copy(storey.originalPosition);
      }
    }
    for (const element of index.elements.values()) {
      element.root.position.copy(element.originalPosition);
    }

    if (explodeFactor > 0 && index.storeys.size > 1) {
      const storeys = [...index.storeys.values()].sort((left, right) =>
        left.name.localeCompare(right.name),
      );
      const center = (storeys.length - 1) / 2;
      storeys.forEach((storey, position) => {
        if (storey.root !== null && storey.originalPosition !== null) {
          storey.root.position.y =
            storey.originalPosition.y + (position - center) * explodeFactor * 4;
        }
      });
    } else if (explodeFactor > 0 && index.storeys.size === 1) {
      const center = index.bounds.getCenter(new THREE.Vector3());
      for (const element of index.elements.values()) {
        const elementCenter = new THREE.Box3()
          .setFromObject(element.root)
          .getCenter(new THREE.Vector3());
        const direction = elementCenter.sub(center).setY(0);
        if (direction.lengthSq() > 0) direction.normalize();
        element.root.position.copy(element.originalPosition).addScaledVector(direction, explodeFactor * 1.6);
      }
    }

    for (const [globalId, element] of index.elements) {
      element.root.visible = visible.has(element.storeyId);
      const appearance = elementAppearance(visualization, metrics.get(globalId)?.metrics, range);
      for (const mesh of element.meshes) {
        const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
        for (const material of materials) {
          const originalColor = materialColors.get(material);
          if ("color" in material && material.color instanceof THREE.Color) {
            if (appearance.color !== null) material.color.copy(appearance.color);
            else if (originalColor !== null && originalColor !== undefined) {
              material.color.copy(originalColor);
            }
          }
          if ("emissive" in material && material.emissive instanceof THREE.Color) {
            material.emissive.set(globalId === selectedGlobalId ? "#28d7f2" : "#000000");
            if (
              "emissiveIntensity" in material &&
              typeof material.emissiveIntensity === "number"
            ) {
              material.emissiveIntensity = globalId === selectedGlobalId ? 0.42 : 0;
            }
          }
          material.opacity = opacity;
          material.transparent = opacity < 0.999;
          material.depthWrite = opacity >= 0.95;
          material.clippingPlanes = plane === null ? [] : [plane];
          material.needsUpdate = true;
        }
      }
    }
  }, [
    explodeFactor,
    index,
    materialColors,
    metrics,
    opacity,
    sectionAxis,
    sectionEnabled,
    sectionOffset,
    selectedGlobalId,
    visibleStoreys,
    visualization,
  ]);

  const handleClick = (event: ThreeEvent<MouseEvent>): void => {
    event.stopPropagation();
    onSelect(findElementMetadata(event.object)?.ifcGlobalId ?? null);
  };

  return <primitive object={scene} onClick={handleClick} />;
}

export function BimViewport(props: BimViewportProps): React.ReactNode {
  const background = props.theme === "dark" ? "#11161c" : "#e9ece9";
  const grid = props.theme === "dark" ? "#3d4a55" : "#9ba4a0";
  return (
    <div className="viewport-canvas" data-testid="viewer-viewport">
      <Canvas
        aria-label="Interactive 3D building model"
        camera={{ position: [12, 9, 12], fov: 42, near: 0.01, far: 10_000 }}
        dpr={[1, 1.5]}
        frameloop="demand"
        gl={{ antialias: true, powerPreference: "high-performance" }}
        onCreated={({ gl }) => {
          gl.localClippingEnabled = true;
        }}
        onPointerMissed={() => props.onSelect(null)}
        fallback={<p role="alert">WebGL is unavailable on this device.</p>}
      >
        <color attach="background" args={[background]} />
        <ambientLight intensity={1.1} />
        <hemisphereLight args={["#d8f2f5", "#5e5548", 1.25]} />
        <directionalLight position={[12, 18, 8]} intensity={2.2} />
        <Grid
          args={[80, 80]}
          cellColor={grid}
          sectionColor={props.theme === "dark" ? "#5e727e" : "#75827d"}
          cellSize={0.5}
          sectionSize={5}
          fadeDistance={45}
          fadeStrength={2}
          infiniteGrid
        />
        <SceneErrorBoundary onError={props.onError}>
          <Suspense fallback={<Html center className="canvas-loading">INDEXING MODEL</Html>}>
            <Bounds fit clip observe margin={1.25}>
              <BimModel {...props} />
              <CameraReset token={props.resetToken} />
            </Bounds>
          </Suspense>
        </SceneErrorBoundary>
        <OrbitControls
          makeDefault
          enableDamping
          dampingFactor={0.08}
          minDistance={0.2}
          maxDistance={2_000}
          onChange={props.onCameraDirty}
        />
      </Canvas>
    </div>
  );
}
