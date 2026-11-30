import { proxyRevisionRequest } from "@/server/structuraProxy";

interface RouteContext {
  params: Promise<{ revisionId: string }>;
}

export async function GET(_request: Request, context: RouteContext): Promise<Response> {
  const { revisionId } = await context.params;
  return proxyRevisionRequest(revisionId, "/glb", "POST");
}
