import { ViewerApplication } from "@/features/viewer/components/ViewerApplication";

interface HomePageProps {
  searchParams: Promise<{ revision?: string | string[] }>;
}

export default async function HomePage({ searchParams }: HomePageProps): Promise<React.ReactNode> {
  const query = await searchParams;
  const revision = Array.isArray(query.revision) ? query.revision[0] : query.revision;
  const revisionId = revision?.trim() || null;
  return (
    <ViewerApplication
      key={revisionId ?? "building-architecture-reference"}
      initialRevisionId={revisionId}
    />
  );
}
