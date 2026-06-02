import { BlueprintClient } from "@/components/repo/BlueprintClient";

type Props = {
  params: Promise<{ repoId: string }>;
};

export default async function BlueprintPage({ params }: Props) {
  const { repoId } = await params;
  return <BlueprintClient repoId={repoId} />;
}
