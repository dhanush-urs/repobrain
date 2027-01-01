"use client";
import { useState } from "react";
import { Copy, Check } from "lucide-react";

type Props = {
  text: string;
  label?: string;
  className?: string;
};

export function CopyButton({ text, label, className = "" }: Props) {
  const [copied, setCopied] = useState(false);

  const copy = () => {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  return (
    <button
      onClick={copy}
      title={label ?? "Copy to clipboard"}
      className={`inline-flex items-center gap-1.5 rounded px-2 py-1 text-[10px] font-medium
        text-muted hover:text-foreground hover:bg-white/[0.04] transition-colors ${className}`}
    >
      {copied ? (
        <>
          <Check size={11} className="text-success" />
          {label ? "Copied!" : ""}
        </>
      ) : (
        <>
          <Copy size={11} />
          {label ?? ""}
        </>
      )}
    </button>
  );
}
