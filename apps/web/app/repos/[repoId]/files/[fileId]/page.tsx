import { redirect } from "next/navigation";

type Props = {
  params: Promise<{ repoId: string; fileId: string }>;
};

export default async function FileDetailPage({ params }: Props) {
  const { repoId, fileId } = await params;
  
  // The old dedicated file inspector has been deprecated in favor of the new unified split-pane 
  // File Inspector Workspace. We simply redirect to the new route parameters.
  redirect(`/repos/${repoId}/files?file=${fileId}`);
}
