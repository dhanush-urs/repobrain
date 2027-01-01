import { SearchForm } from "@/components/repo/SearchForm";
import { Search } from "lucide-react";

type Props = {
  params: Promise<{ repoId: string }>;
};

export const dynamic = "force-dynamic";

export default async function RepoSearchPage({ params }: Props) {
  const { repoId } = await params;

  return (
    <div className="space-y-6 pb-16">
      <header className="secondary-focus">
        <div className="flex items-center gap-3">
          <Search size={20} className="text-muted shrink-0" />
          <div>
            <h1 className="text-title">Code Search</h1>
            <p className="text-body">
              Search symbols, routes, services, and code patterns across the
              indexed repository.
            </p>
          </div>
        </div>
      </header>

      <div className="animate-in fade-in slide-in-from-bottom-4 duration-500">
        <SearchForm repoId={repoId} />
      </div>
    </div>
  );
}
