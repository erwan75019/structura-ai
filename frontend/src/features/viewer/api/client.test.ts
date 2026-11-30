import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  loadModelBundle,
  ViewerApiError,
} from "@/features/viewer/api/client";

const VALID_REVISION_ID = "d9428888-122b-4a35-9ba0-7a5f71be0746";

function jsonResponse(value: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

function report(): Record<string, unknown> {
  return {
    source: "reference.ifc",
    schema: "IFC4",
    statistics: { analyzed_elements: 1, total_triangles: 12 },
    elements: [],
  };
}

describe("loadModelBundle", () => {
  const fetchMock = vi.fn<typeof fetch>();
  const revokeObjectURL = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    revokeObjectURL.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: vi.fn(() => "blob:structura-model"),
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: revokeObjectURL,
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it("loads the bundled buildingSMART reference and its evidence", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(report()));
    const bundle = await loadModelBundle(null, new AbortController().signal);
    expect(fetchMock).toHaveBeenCalledWith(
      "/models/building-architecture.mesh.json",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(bundle.modelUrl).toBe("/models/building-architecture.glb");
    expect(bundle.meshReport?.source).toBe("reference.ifc");
    expect(bundle.revision).toBeNull();
    expect(bundle.warning).toBeNull();
  });

  it("keeps the reference geometry usable if evidence is unavailable", async () => {
    fetchMock.mockResolvedValueOnce(new Response("down", { status: 503 }));
    const bundle = await loadModelBundle("", new AbortController().signal);
    expect(bundle.meshReport).toBeNull();
    expect(bundle.warning).toContain("mesh-quality evidence");
  });

  it("loads revision identity, GLB and mesh analysis through same-origin routes", async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse({
          id: VALID_REVISION_ID,
          source_filename: "hospital.ifc",
          revision_number: 3,
          elements: [],
        }),
      )
      .mockResolvedValueOnce(
        new Response(new Blob(["glb"]), {
          headers: {
            "content-type": "model/gltf-binary",
            "x-request-id": "request-7",
          },
        }),
      )
      .mockResolvedValueOnce(jsonResponse({ result: report() }));

    const bundle = await loadModelBundle(VALID_REVISION_ID, new AbortController().signal);

    expect(fetchMock).toHaveBeenNthCalledWith(1, `/api/structura/revisions/${VALID_REVISION_ID}`, {
      signal: expect.any(AbortSignal),
    });
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      `/api/structura/revisions/${VALID_REVISION_ID}/mesh`,
      expect.objectContaining({ method: "POST" }),
    );
    expect(bundle).toMatchObject({
      modelUrl: "blob:structura-model",
      label: "hospital.ifc",
      requestId: "request-7",
      warning: null,
    });
    bundle.release?.();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:structura-model");
  });

  it("retains revision geometry when mesh analysis fails", async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse({ id: VALID_REVISION_ID, source_filename: "model.ifc", elements: [] }),
      )
      .mockResolvedValueOnce(
        new Response(new Blob(["glb"]), { headers: { "content-type": "model/gltf-binary" } }),
      )
      .mockResolvedValueOnce(jsonResponse({ error: {} }, 500));
    const bundle = await loadModelBundle(VALID_REVISION_ID, new AbortController().signal);
    expect(bundle.meshReport).toBeNull();
    expect(bundle.warning).toContain("mesh-quality analysis failed");
  });

  it("rejects invalid identifiers before issuing a request", async () => {
    await expect(loadModelBundle("not-a-uuid", new AbortController().signal)).rejects.toMatchObject({
      code: "invalid_revision_id",
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("normalizes structured and non-JSON service errors", async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse(
          {
            error: {
              code: "revision_not_found",
              message: "Revision does not exist",
              request_id: "api-42",
            },
          },
          404,
        ),
      )
      .mockResolvedValueOnce(new Response(new Blob(["glb"]), { status: 200 }))
      .mockResolvedValueOnce(jsonResponse({}, 500));
    await expect(
      loadModelBundle(VALID_REVISION_ID, new AbortController().signal),
    ).rejects.toEqual(new ViewerApiError("revision_not_found", "Revision does not exist", "api-42"));

    fetchMock.mockReset();
    fetchMock
      .mockResolvedValueOnce(new Response("gateway", { status: 502, headers: { "x-request-id": "gw" } }))
      .mockResolvedValueOnce(new Response("", { status: 500 }))
      .mockResolvedValueOnce(new Response("", { status: 500 }));
    await expect(
      loadModelBundle(VALID_REVISION_ID, new AbortController().signal),
    ).rejects.toMatchObject({ code: "api_error", requestId: "gw" });
  });

  it("rejects malformed metadata, mesh reports and GLB content types", async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ id: VALID_REVISION_ID }))
      .mockResolvedValueOnce(new Response(new Blob(["glb"]), { headers: { "content-type": "text/plain" } }))
      .mockResolvedValueOnce(jsonResponse({ result: report() }));
    await expect(
      loadModelBundle(VALID_REVISION_ID, new AbortController().signal),
    ).rejects.toMatchObject({ code: "invalid_revision_response" });

    fetchMock.mockReset();
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse({ id: VALID_REVISION_ID, source_filename: "model.ifc", elements: [] }),
      )
      .mockResolvedValueOnce(
        new Response(new Blob(["glb"]), { headers: { "content-type": "model/gltf-binary" } }),
      )
      .mockResolvedValueOnce(jsonResponse({ result: { source: "bad" } }));
    await expect(
      loadModelBundle(VALID_REVISION_ID, new AbortController().signal),
    ).rejects.toMatchObject({ code: "invalid_mesh_response" });
    expect(URL.createObjectURL).not.toHaveBeenCalled();

    fetchMock.mockReset();
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse({ id: VALID_REVISION_ID, source_filename: "model.ifc", elements: [] }),
      )
      .mockResolvedValueOnce(new Response("not glb", { headers: { "content-type": "text/plain" } }))
      .mockResolvedValueOnce(jsonResponse({ result: report() }));
    await expect(
      loadModelBundle(VALID_REVISION_ID, new AbortController().signal),
    ).rejects.toMatchObject({ code: "invalid_glb_response" });
  });
});
