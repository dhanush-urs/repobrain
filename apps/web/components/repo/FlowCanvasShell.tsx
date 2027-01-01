"use client";

import dynamic from "next/dynamic";
import { Loader2 } from "lucide-react";

function FlowLoadingFallback() {
  return (
    <div className="flex h-[500px] w-full items-center justify-center p-12">
      <div className="flex flex-col items-center gap-4 text-slate-500">
        <Loader2 className="h-6 w-6 animate-spin text-violet-500/50" />
        <span className="text-sm font-medium">
          Loading execution mapping engine...
        </span>
      </div>
    </div>
  );
}

const DynamicFlowCanvas = dynamic(
  () => import("./FlowCanvas").then((mod) => mod.FlowCanvas),
  {
    ssr: false,
    loading: () => <FlowLoadingFallback />,
  }
);

export function FlowCanvasShell(props: any) {
  return <DynamicFlowCanvas {...props} />;
}
