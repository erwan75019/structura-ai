"use client";

import { useCallback, useEffect, useReducer, useRef } from "react";

import { loadModelBundle } from "@/features/viewer/api/client";
import type { ModelBundle, ViewerErrorShape } from "@/features/viewer/contracts";

interface BundleState {
  status: "loading" | "ready" | "error";
  bundle: ModelBundle | null;
  error: ViewerErrorShape | null;
  request: number;
}

type BundleAction =
  | { type: "loading"; request: number }
  | { type: "ready"; request: number; bundle: ModelBundle }
  | { type: "error"; request: number; error: ViewerErrorShape };

const initialState: BundleState = {
  status: "loading",
  bundle: null,
  error: null,
  request: 0,
};

function reducer(state: BundleState, action: BundleAction): BundleState {
  if (action.request < state.request) return state;
  switch (action.type) {
    case "loading":
      return { status: "loading", bundle: null, error: null, request: action.request };
    case "ready":
      return { status: "ready", bundle: action.bundle, error: null, request: action.request };
    case "error":
      return { status: "error", bundle: null, error: action.error, request: action.request };
  }
}

export function normalizeViewerError(error: unknown): ViewerErrorShape {
  if (
    typeof error === "object" &&
    error !== null &&
    "code" in error &&
    "message" in error
  ) {
    return {
      code: String(error.code),
      message: String(error.message),
      requestId: "requestId" in error ? String(error.requestId || "") || null : null,
    };
  }
  return {
    code: "viewer_load_failed",
    message: "The model could not be loaded",
    requestId: null,
  };
}

export function useModelBundle(revisionId: string | null) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const [retryToken, triggerRetry] = useReducer((value: number) => value + 1, 0);
  const sequence = useRef(0);
  const retry = useCallback(() => triggerRetry(), []);

  useEffect(() => {
    const controller = new AbortController();
    const request = ++sequence.current;
    let release: (() => void) | null = null;
    dispatch({ type: "loading", request });
    void loadModelBundle(revisionId, controller.signal)
      .then((bundle) => {
        if (controller.signal.aborted) {
          bundle.release?.();
          return;
        }
        release = bundle.release;
        dispatch({ type: "ready", request, bundle });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          dispatch({ type: "error", request, error: normalizeViewerError(error) });
        }
      });
    return () => {
      controller.abort();
      release?.();
    };
  }, [revisionId, retryToken]);

  return { ...state, retry };
}
