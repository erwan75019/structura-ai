import type {
  MeshAnalysisEnvelope,
  MeshReport,
  ModelBundle,
  RevisionDetail,
  ViewerErrorShape,
} from "@/features/viewer/contracts";
import { isUuid } from "@/features/viewer/contracts";

const REFERENCE_MODEL_URL = "/models/building-architecture.glb";
const REFERENCE_REPORT_URL = "/models/building-architecture.mesh.json";

export class ViewerApiError extends Error implements ViewerErrorShape {
  readonly code: string;
  readonly requestId: string | null;

  constructor(code: string, message: string, requestId: string | null = null) {
    super(message);
    this.name = "ViewerApiError";
    this.code = code;
    this.requestId = requestId;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

async function errorFromResponse(response: Response): Promise<ViewerApiError> {
  const requestId = response.headers.get("x-request-id");
  try {
    const payload: unknown = await response.json();
    if (isRecord(payload) && isRecord(payload.error)) {
      const code = typeof payload.error.code === "string" ? payload.error.code : "api_error";
      const message =
        typeof payload.error.message === "string"
          ? payload.error.message
          : "The STRUCTURA service rejected the request";
      const errorRequestId =
        typeof payload.error.request_id === "string" ? payload.error.request_id : requestId;
      return new ViewerApiError(code, message, errorRequestId);
    }
  } catch {
    // Fall through to a safe transport error without exposing upstream content.
  }
  return new ViewerApiError(
    "api_error",
    `The STRUCTURA service returned HTTP ${response.status}`,
    requestId,
  );
}

async function requireJson<T>(response: Response): Promise<T> {
  if (!response.ok) throw await errorFromResponse(response);
  return (await response.json()) as T;
}

function validateRevision(value: unknown): RevisionDetail {
  if (
    !isRecord(value) ||
    typeof value.id !== "string" ||
    typeof value.source_filename !== "string" ||
    !Array.isArray(value.elements)
  ) {
    throw new ViewerApiError("invalid_revision_response", "Revision metadata is malformed");
  }
  return value as unknown as RevisionDetail;
}

function validateReport(value: unknown): MeshReport {
  if (
    !isRecord(value) ||
    typeof value.source !== "string" ||
    !isRecord(value.statistics) ||
    !Array.isArray(value.elements)
  ) {
    throw new ViewerApiError("invalid_mesh_response", "Mesh-quality data is malformed");
  }
  return value as unknown as MeshReport;
}

async function loadReference(signal: AbortSignal): Promise<ModelBundle> {
  let report: MeshReport | null = null;
  let warning: string | null = null;
  try {
    report = validateReport(await requireJson<unknown>(await fetch(REFERENCE_REPORT_URL, { signal })));
  } catch (error) {
    if (signal.aborted) throw error;
    warning = "The reference model is available, but its mesh-quality evidence could not be loaded.";
  }
  return {
    modelUrl: REFERENCE_MODEL_URL,
    meshReport: report,
    revision: null,
    label: "buildingSMART reference · Building Architecture",
    warning,
    requestId: null,
    release: null,
  };
}

async function loadRevision(revisionId: string, signal: AbortSignal): Promise<ModelBundle> {
  if (!isUuid(revisionId)) {
    throw new ViewerApiError("invalid_revision_id", "Revision ID must be a valid UUID");
  }
  const base = `/api/structura/revisions/${revisionId}`;
  const [revisionResponse, glbResponse, meshResponse] = await Promise.all([
    fetch(base, { signal }),
    fetch(`${base}/glb`, { signal }),
    fetch(`${base}/mesh`, { method: "POST", signal }),
  ]);
  const revision = validateRevision(await requireJson<unknown>(revisionResponse));
  if (!glbResponse.ok) throw await errorFromResponse(glbResponse);
  const contentType = glbResponse.headers.get("content-type") ?? "";
  if (!contentType.startsWith("model/gltf-binary")) {
    throw new ViewerApiError("invalid_glb_response", "The model response is not a binary glTF");
  }
  let report: MeshReport | null = null;
  let warning: string | null = null;
  if (meshResponse.ok) {
    const envelope = await requireJson<MeshAnalysisEnvelope>(meshResponse);
    report = validateReport(envelope.result);
  } else {
    warning = "The model is available, but mesh-quality analysis failed.";
  }
  const modelUrl = URL.createObjectURL(await glbResponse.blob());
  return {
    modelUrl,
    meshReport: report,
    revision,
    label: revision.source_filename,
    warning,
    requestId: glbResponse.headers.get("x-request-id"),
    release: () => URL.revokeObjectURL(modelUrl),
  };
}

export function loadModelBundle(
  revisionId: string | null,
  signal: AbortSignal,
): Promise<ModelBundle> {
  return revisionId === null || revisionId === "" ? loadReference(signal) : loadRevision(revisionId, signal);
}
