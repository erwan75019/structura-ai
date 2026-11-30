import { NextResponse } from "next/server";

import { isUuid } from "@/features/viewer/contracts";

const DEFAULT_API_URL = "http://127.0.0.1:8000/api/v1";
const UPSTREAM_TIMEOUT_MS = 120_000;

function apiBaseUrl(): URL {
  const raw = process.env.STRUCTURA_API_URL ?? DEFAULT_API_URL;
  const parsed = new URL(raw);
  if (!["http:", "https:"].includes(parsed.protocol)) {
    throw new Error("STRUCTURA_API_URL must use HTTP or HTTPS");
  }
  parsed.pathname = parsed.pathname.replace(/\/$/, "");
  return parsed;
}

export function invalidRevisionResponse(): NextResponse {
  return NextResponse.json(
    {
      error: {
        code: "invalid_revision_id",
        message: "Revision ID must be a valid UUID",
        request_id: "viewer-proxy",
        details: null,
      },
    },
    { status: 422 },
  );
}

export async function proxyRevisionRequest(
  revisionId: string,
  suffix: "" | "/glb" | "/mesh-quality",
  method: "GET" | "POST",
): Promise<Response> {
  if (!isUuid(revisionId)) return invalidRevisionResponse();
  const upstream = apiBaseUrl();
  upstream.pathname = `${upstream.pathname}/revisions/${revisionId}${suffix}`;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), UPSTREAM_TIMEOUT_MS);
  let response: Response;
  try {
    response = await fetch(upstream, {
      method,
      cache: "no-store",
      signal: controller.signal,
      headers: { "X-Request-ID": crypto.randomUUID() },
    });
  } catch (error) {
    const timedOut = error instanceof DOMException && error.name === "AbortError";
    return NextResponse.json(
      {
        error: {
          code: timedOut ? "upstream_timeout" : "upstream_unavailable",
          message: timedOut
            ? "STRUCTURA model processing timed out"
            : "STRUCTURA API is unavailable",
          request_id: "viewer-proxy",
          details: null,
        },
      },
      { status: timedOut ? 504 : 503 },
    );
  } finally {
    clearTimeout(timeout);
  }

  const headers = new Headers();
  for (const name of [
    "content-type",
    "content-length",
    "content-disposition",
    "x-analysis-run-id",
    "x-request-id",
  ]) {
    const value = response.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  headers.set("cache-control", "no-store");
  headers.set("x-content-type-options", "nosniff");
  return new Response(response.body, { status: response.status, headers });
}
