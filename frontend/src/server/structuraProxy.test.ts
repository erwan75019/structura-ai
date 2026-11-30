import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  invalidRevisionResponse,
  proxyRevisionRequest,
} from "@/server/structuraProxy";

const VALID_REVISION_ID = "d9428888-122b-4a35-9ba0-7a5f71be0746";

describe("STRUCTURA viewer proxy", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("STRUCTURA_API_URL", "https://api.example.test/api/v1/");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("rejects malformed revision identifiers", async () => {
    const direct = invalidRevisionResponse();
    expect(direct.status).toBe(422);
    const response = await proxyRevisionRequest("bad", "/glb", "POST");
    expect(response.status).toBe(422);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("forwards only the supported revision route and safe response headers", async () => {
    fetchMock.mockResolvedValue(
      new Response("glb", {
        status: 200,
        headers: {
          "content-type": "model/gltf-binary",
          "content-length": "3",
          "x-request-id": "api-7",
          "set-cookie": "must-not-leak=1",
        },
      }),
    );

    const response = await proxyRevisionRequest(VALID_REVISION_ID, "/glb", "POST");

    const [url, options] = fetchMock.mock.calls[0] ?? [];
    expect(String(url)).toBe(`https://api.example.test/api/v1/revisions/${VALID_REVISION_ID}/glb`);
    expect(options).toMatchObject({ method: "POST", cache: "no-store" });
    expect(response.headers.get("content-type")).toBe("model/gltf-binary");
    expect(response.headers.get("x-request-id")).toBe("api-7");
    expect(response.headers.get("set-cookie")).toBeNull();
    expect(response.headers.get("x-content-type-options")).toBe("nosniff");
  });

  it("returns a bounded service error when upstream is unavailable", async () => {
    fetchMock.mockRejectedValue(new TypeError("connection secret"));
    const response = await proxyRevisionRequest(VALID_REVISION_ID, "", "GET");
    expect(response.status).toBe(503);
    await expect(response.json()).resolves.toMatchObject({
      error: { code: "upstream_unavailable", message: "STRUCTURA API is unavailable" },
    });
  });

  it("rejects a non-HTTP upstream configuration", async () => {
    vi.stubEnv("STRUCTURA_API_URL", "file:///private/model");
    await expect(proxyRevisionRequest(VALID_REVISION_ID, "", "GET")).rejects.toThrow(
      "must use HTTP or HTTPS",
    );
  });
});
