import { redirect } from "next/navigation";

type Props = {
  params: Promise<{ repoId: string; fileId: string }>;
  searchParams: Promise<{ line?: string }>;
};

export default async function FileDetailPage({ params, searchParams }: Props) {
  const { repoId, fileId } = await params;
  const sp = await searchParams;
  
  // The old dedicated file inspector has been deprecated in favor of the new unified split-pane 
  // File Inspector Workspace. We simply redirect to the new route parameters.
  let url = `/repos/${repoId}/files?file=${fileId}`;
  if (sp.line) {
    url += `&line=${sp.line}`;
  }
  redirect(url);
}
