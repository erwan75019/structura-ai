import * as THREE from "three";

import { UNASSIGNED_STOREY_ID } from "@/features/viewer/contracts";

export interface ElementMetadata {
  entityId: number;
  ifcGlobalId: string;
  ifcClass: string;
  name: string | null;
  predefinedType: string | null;
  storey:
    | { ifcGlobalId: string; name: string | null }
    | { assigned: false };
  materialIssue: string | null;
}

export interface IndexedElement {
  metadata: ElementMetadata;
  root: THREE.Object3D;
  meshes: THREE.Mesh[];
  storeyId: string;
  originalPosition: THREE.Vector3;
}

export interface IndexedStorey {
  id: string;
  name: string;
  root: THREE.Object3D | null;
  elementIds: string[];
  originalPosition: THREE.Vector3 | null;
}

export interface SceneIndex {
  elements: Map<string, IndexedElement>;
  storeys: Map<string, IndexedStorey>;
  bounds: THREE.Box3;
}

function isElementMetadata(value: unknown): value is ElementMetadata {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Partial<ElementMetadata>;
  return (
    typeof candidate.entityId === "number" &&
    typeof candidate.ifcGlobalId === "string" &&
    typeof candidate.ifcClass === "string" &&
    "storey" in candidate
  );
}

function structuraMetadata(object: THREE.Object3D): unknown {
  return object.userData.structura;
}

function storeyRootFor(object: THREE.Object3D): THREE.Object3D | null {
  for (let current = object.parent; current !== null; current = current.parent) {
    const metadata = structuraMetadata(current);
    if (
      typeof metadata === "object" &&
      metadata !== null &&
      (metadata as { ifcClass?: unknown }).ifcClass === "IfcBuildingStorey"
    ) {
      return current;
    }
    if (
      typeof metadata === "object" &&
      metadata !== null &&
      (metadata as { ifcClass?: unknown }).ifcClass === "UnassignedStorey"
    ) {
      return current;
    }
  }
  return null;
}

export function findElementMetadata(object: THREE.Object3D): ElementMetadata | null {
  for (let current: THREE.Object3D | null = object; current !== null; current = current.parent) {
    const metadata = structuraMetadata(current);
    if (isElementMetadata(metadata)) return metadata;
  }
  return null;
}

export function buildSceneIndex(scene: THREE.Object3D): SceneIndex {
  const elements = new Map<string, IndexedElement>();
  const storeys = new Map<string, IndexedStorey>();

  scene.traverse((object) => {
    const metadata = structuraMetadata(object);
    if (!isElementMetadata(metadata)) return;
    if (elements.has(metadata.ifcGlobalId)) {
      throw new Error(`Duplicate IFC GlobalId in GLB: ${metadata.ifcGlobalId}`);
    }
    const meshes: THREE.Mesh[] = [];
    object.traverse((child) => {
      if (child instanceof THREE.Mesh) meshes.push(child);
    });
    if (meshes.length === 0) return;
    const assignedStorey = "ifcGlobalId" in metadata.storey ? metadata.storey : null;
    const storeyId = assignedStorey?.ifcGlobalId ?? UNASSIGNED_STOREY_ID;
    const groupRoot = storeyRootFor(object);
    elements.set(metadata.ifcGlobalId, {
      metadata,
      root: object,
      meshes,
      storeyId,
      originalPosition: object.position.clone(),
    });
    const currentStorey = storeys.get(storeyId);
    if (currentStorey) {
      currentStorey.elementIds.push(metadata.ifcGlobalId);
    } else {
      storeys.set(storeyId, {
        id: storeyId,
        name: assignedStorey?.name ?? "Unassigned",
        root: groupRoot,
        elementIds: [metadata.ifcGlobalId],
        originalPosition: groupRoot?.position.clone() ?? null,
      });
    }
  });

  if (elements.size === 0) throw new Error("The GLB contains no indexed IFC elements");
  for (const storey of storeys.values()) storey.elementIds.sort();
  return { elements, storeys, bounds: new THREE.Box3().setFromObject(scene) };
}
