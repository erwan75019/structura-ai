import { describe, expect, it } from "vitest";
import * as THREE from "three";

import { UNASSIGNED_STOREY_ID } from "@/features/viewer/contracts";
import {
  buildSceneIndex,
  findElementMetadata,
} from "@/features/viewer/scene/sceneIndex";

function addElement(
  parent: THREE.Object3D,
  globalId: string,
  storey: { ifcGlobalId: string; name: string | null } | { assigned: false },
): THREE.Mesh {
  const element = new THREE.Group();
  element.position.set(1, 2, 3);
  element.userData.structura = {
    entityId: 42,
    ifcGlobalId: globalId,
    ifcClass: "IfcWall",
    name: "Test wall",
    predefinedType: "STANDARD",
    storey,
    materialIssue: null,
  };
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial());
  element.add(mesh);
  parent.add(element);
  return mesh;
}

describe("buildSceneIndex", () => {
  it("indexes assigned and unassigned IFC elements with spatial roots", () => {
    const scene = new THREE.Group();
    const storey = new THREE.Group();
    storey.position.y = 4;
    storey.userData.structura = { ifcClass: "IfcBuildingStorey" };
    scene.add(storey);
    const mesh = addElement(storey, "wall-a", { ifcGlobalId: "level-0", name: "Ground" });
    addElement(scene, "wall-b", { assigned: false });

    const index = buildSceneIndex(scene);

    expect(index.elements.size).toBe(2);
    expect(index.storeys.get("level-0")).toMatchObject({ name: "Ground", root: storey });
    expect(index.storeys.get(UNASSIGNED_STOREY_ID)?.name).toBe("Unassigned");
    expect(index.elements.get("wall-a")?.originalPosition.toArray()).toEqual([1, 2, 3]);
    expect(findElementMetadata(mesh)?.ifcGlobalId).toBe("wall-a");
    expect(index.bounds.isEmpty()).toBe(false);
  });

  it("recognizes the exporter unassigned-storey group", () => {
    const scene = new THREE.Group();
    const unassigned = new THREE.Group();
    unassigned.userData.structura = { ifcClass: "UnassignedStorey" };
    scene.add(unassigned);
    addElement(unassigned, "orphan", { assigned: false });
    expect(buildSceneIndex(scene).storeys.get(UNASSIGNED_STOREY_ID)?.root).toBe(unassigned);
  });

  it("rejects duplicate GlobalIds and scenes without IFC geometry", () => {
    const duplicate = new THREE.Group();
    addElement(duplicate, "same", { assigned: false });
    addElement(duplicate, "same", { assigned: false });
    expect(() => buildSceneIndex(duplicate)).toThrow("Duplicate IFC GlobalId");
    expect(() => buildSceneIndex(new THREE.Group())).toThrow("no indexed IFC elements");
  });

  it("ignores malformed metadata and metadata groups without meshes", () => {
    const scene = new THREE.Group();
    const malformed = new THREE.Group();
    malformed.userData.structura = { ifcGlobalId: "missing-fields" };
    scene.add(malformed);
    const emptyElement = new THREE.Group();
    emptyElement.userData.structura = {
      entityId: 1,
      ifcGlobalId: "empty",
      ifcClass: "IfcDoor",
      storey: { assigned: false },
    };
    scene.add(emptyElement);
    addElement(scene, "valid", { assigned: false });
    const index = buildSceneIndex(scene);
    expect([...index.elements.keys()]).toEqual(["valid"]);
    expect(findElementMetadata(malformed)).toBeNull();
  });
});
