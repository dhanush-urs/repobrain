"use client";

import dynamic from "next/dynamic";
import { Loader2 } from "lucide-react";

function GraphLoadingFallback() {
  return (
    <div className="flex h-full w-full items-center justify-center p-12">
      <div className="flex flex-col items-center gap-4 text-slate-500">
        <Loader2 className="h-6 w-6 animate-spin text-indigo-500/50" />
        <span className="text-sm font-medium">
          Loading visualization engine...
        </span>
      </div>
    </div>
  );
}

const DynamicGraphClient = dynamic(
  () => import("./GraphClient").then((mod) => mod.GraphClient),
  {
    ssr: false,
    loading: () => <GraphLoadingFallback />,
  }
);

export function GraphClientShell(props: any) {
  return <DynamicGraphClient {...props} />;
}
