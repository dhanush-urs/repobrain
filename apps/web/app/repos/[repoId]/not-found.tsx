import Link from "next/link";
import { Github, Search, ArrowLeft } from "lucide-react";

export default function RepoNotFound() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center p-8 text-center">
      <div className="mb-6 rounded-full bg-muted/30 p-4 text-muted">
        <Github size={48} />
      </div>
      <h2 className="mb-2 text-2xl font-bold text-foreground">
        Repository Not Found
      </h2>
      <p className="mb-8 max-w-md text-muted">
        The repository you&apos;re looking for doesn&apos;t exist or may have
        been removed.
      </p>
      <div className="flex gap-4">
        <Link href="/">
          <button className="rounded-lg bg-indigo-600 px-6 py-2 font-semibold text-white transition-colors hover:bg-indigo-500 flex items-center gap-2">
            <ArrowLeft size={16} />
            Back to Repositories
          </button>
        </Link>
        <Link href="/">
          <button className="rounded-lg border border-muted/30 px-6 py-2 font-semibold text-foreground transition-colors hover:bg-muted/50 flex items-center gap-2">
            <Search size={16} />
            Add New Repository
          </button>
        </Link>
      </div>
    </div>
  );
}
