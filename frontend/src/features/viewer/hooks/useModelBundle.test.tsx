import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ModelBundle } from "@/features/viewer/contracts";
import {
  normalizeViewerError,
  useModelBundle,
} from "@/features/viewer/hooks/useModelBundle";

const loadModelBundleMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/viewer/api/client", () => ({
  loadModelBundle: loadModelBundleMock,
}));

function bundle(release: (() => void) | null = null): ModelBundle {
  return {
    modelUrl: "/model.glb",
    meshReport: null,
    revision: null,
    label: "model.ifc",
    warning: null,
    requestId: null,
    release,
  };
}

describe("useModelBundle", () => {
  beforeEach(() => loadModelBundleMock.mockReset());

  it("loads a bundle and releases its object URL on unmount", async () => {
    const release = vi.fn();
    loadModelBundleMock.mockResolvedValue(bundle(release));
    const { result, unmount } = renderHook(() => useModelBundle(null));
    expect(result.current.status).toBe("loading");
    await waitFor(() => expect(result.current.status).toBe("ready"));
    expect(result.current.bundle?.label).toBe("model.ifc");
    unmount();
    expect(release).toHaveBeenCalledOnce();
  });

  it("normalizes structured service failures for presentation", () => {
    expect(
      normalizeViewerError({
        code: "upstream_unavailable",
        message: "Service unavailable",
        requestId: "req-9",
      }),
    ).toEqual({
      code: "upstream_unavailable",
      message: "Service unavailable",
      requestId: "req-9",
    });
  });

  it("uses a safe error and can retry", async () => {
    loadModelBundleMock.mockRejectedValueOnce(new Error("sensitive details"));
    loadModelBundleMock.mockResolvedValueOnce(bundle());
    const { result } = renderHook(() => useModelBundle(null));
    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.error).toMatchObject({
      code: "viewer_load_failed",
      message: "The model could not be loaded",
    });
    act(() => result.current.retry());
    await waitFor(() => expect(result.current.status).toBe("ready"));
    expect(loadModelBundleMock).toHaveBeenCalledTimes(2);
  });

  it("releases a late bundle after the request is aborted", async () => {
    let resolveLoad: ((value: ModelBundle) => void) | undefined;
    const release = vi.fn();
    loadModelBundleMock.mockReturnValue(
      new Promise<ModelBundle>((resolve) => {
        resolveLoad = resolve;
      }),
    );
    const { unmount } = renderHook(() => useModelBundle(null));
    unmount();
    await act(async () => resolveLoad?.(bundle(release)));
    expect(release).toHaveBeenCalledOnce();
  });
});
