import React, { useState } from "react";
import { ChevronDown, ChevronRight, Terminal } from "lucide-react";

type Props = {
  data: any;
  label?: string;
};

export function RawDataViewer({ data, label = "View raw data" }: Props) {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <div className="mt-4 border-t border-white/5 pt-3">
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-1.5 text-[11px] font-mono text-muted-foreground hover:text-foreground transition-colors interactive-click"
      >
        {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        <Terminal size={12} className="opacity-70" />
        {label}
      </button>

      {isOpen && (
        <div className="mt-3">
          <pre className="text-[11px] font-mono text-slate-400 bg-black/40 rounded-lg p-4 border border-white/[0.05] overflow-auto max-h-96 whitespace-pre-wrap">
            {typeof data === "string" ? data : JSON.stringify(data, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
