import { redirect } from "next/navigation";

type Props = { params: Promise<{ repoId: string }> };

/** /repos/[repoId]/chat → /repos/[repoId]/ask (permanent redirect) */
export default async function ChatRedirectPage({ params }: Props) {
  const { repoId } = await params;
  redirect(`/repos/${repoId}/ask`);
}
