import { proxyRevisionRequest } from "@/server/structuraProxy";

interface RouteContext {
  params: Promise<{ revisionId: string }>;
}

export async function POST(_request: Request, context: RouteContext): Promise<Response> {
  const { revisionId } = await context.params;
  return proxyRevisionRequest(revisionId, "/mesh-quality", "POST");
}
