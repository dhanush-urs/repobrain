"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { getRepositoryFileDetail } from "@/lib/api";
import { DataFileViewer } from "@/components/repo/DataFileViewer";
import { OfficePreviewPane } from "@/components/repo/OfficePreviewPane";
import { Badge } from "@/components/common/Badge";
import { Button } from "@/components/common/Button";
import {
  FileCode,
  FileText,
  Download,
  AlertCircle,
  Database,
  Search,
  MessageSquare,
  X,
  Maximize2,
} from "lucide-react";

type Props = {
  repoId: string;
  fileId: string;
  highlightLines?: number[];
  onClose: () => void;
};

export function FileInspectorPane({
  repoId,
  fileId,
  highlightLines,
  onClose,
}: Props) {
  const [file, setFile] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    setFile(null);

    getRepositoryFileDetail(repoId, fileId)
      .then((data) => {
        if (!active) return;
        if (!data) {
          setError(`File with ID "${fileId}" was not found.`);
        } else {
          setFile(data);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load file.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [repoId, fileId]);

  if (loading) {
    return (
      <div className="flex h-full w-[50vw] min-w-[500px] flex-col animate-pulse bg-slate-950/80 border-l border-white/10 p-6">
        <div className="h-8 w-1/2 rounded bg-white/5 mb-4" />
        <div className="h-4 w-3/4 rounded bg-white/5 mb-8" />
        <div className="flex-1 rounded-lg bg-white/5" />
      </div>
    );
  }

  if (error || !file) {
    return (
      <div className="flex h-full w-[50vw] min-w-[500px] flex-col items-center justify-center bg-slate-950/80 border-l border-white/10 p-6 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-rose-500/10 text-rose-500 mb-4">
          <AlertCircle size={24} />
        </div>
        <h3 className="text-sm font-bold text-slate-200">
          Failed to load file
        </h3>
        <p className="text-xs text-slate-500 mt-2">
          {error || "File not found"}
        </p>
        <Button variant="outline" size="sm" onClick={onClose} className="mt-6">
          Close Inspector
        </Button>
      </div>
    );
  }

  const isImage =
    file?.path && /\.(jpg|jpeg|png|gif|webp|svg)$/i.test(file.path);
  const isPdf = file?.path && /\.pdf$/i.test(file.path);
  const isOffice =
    file?.path &&
    /\.(pptx|ppt|docx|doc|xlsx|xls|odt|odp|ods)$/i.test(file.path);
  const isPpt = file?.path && /\.(pptx|ppt)$/i.test(file.path);

  const rawUrl = `/api/v1/repos/${repoId}/files/${fileId}/raw`;
  const previewUrl = `/api/v1/repos/${repoId}/files/${fileId}/preview`;
  const shouldForceDownload =
    Boolean(isOffice) || Boolean(file?.is_binary && !isImage && !isPdf);
  const rawAssetLinkProps = shouldForceDownload
    ? { download: file?.path?.split("/").pop() || true }
    : { target: "_blank", rel: "noreferrer" as const };

  return (
    <div className="flex h-full w-[50vw] min-w-[500px] flex-col bg-slate-950/95 border-l border-white/10 shadow-2xl backdrop-blur-md z-50">
      {/* Header */}
      <div className="flex flex-col border-b border-white/5 bg-slate-900/50">
        <div className="flex items-center justify-between px-4 py-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
              <FileCode size={16} />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm font-bold text-slate-200 tracking-tight truncate">
                {file.path.split("/").pop()}
              </h2>
              <div className="text-[10px] text-slate-500 font-mono truncate max-w-[350px]">
                {file.path}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <a href={rawUrl} {...rawAssetLinkProps}>
              <Button
                variant="ghost"
                size="xs"
                className="h-7 px-2 text-slate-400 hover:text-white"
              >
                <Download size={14} />
              </Button>
            </a>
            <Link href={`/repos/${repoId}/files/${fileId}`} target="_blank">
              <Button
                variant="ghost"
                size="xs"
                className="h-7 px-2 text-slate-400 hover:text-white"
              >
                <Maximize2 size={14} />
              </Button>
            </Link>
            <div className="w-[1px] h-4 bg-white/10 mx-1" />
            <Button
              variant="ghost"
              size="xs"
              onClick={onClose}
              className="h-7 px-2 text-slate-400 hover:text-rose-400"
            >
              <X size={16} />
            </Button>
          </div>
        </div>

        {/* Context Strip */}
        <div className="flex items-center gap-4 px-4 py-2 border-t border-white/5 bg-white/[0.01]">
          <Metric label="Role" value={file.file_kind} accent />
          <Metric label="Type" value={file.language || "Text"} />
          <Metric label="Lines" value={file.line_count || 0} />
          {file.parse_status && (
            <Badge
              label={file.parse_status}
              tone={file.parse_status === "completed" ? "green" : "blue"}
              className="ml-auto px-2 py-0 text-[9px]"
            />
          )}
        </div>
      </div>

      {/* Viewer */}
      <div className="flex-1 min-h-0 overflow-y-auto custom-scrollbar bg-slate-950">
        {isImage ? (
          <div className="flex flex-col items-center justify-center p-8 min-h-full">
            <div className="relative shadow-lg rounded border border-white/10 overflow-hidden bg-[url('/checkerboard.png')] bg-repeat p-1">
              <img
                src={rawUrl}
                alt={file.path}
                className="max-w-full h-auto rounded-sm"
              />
            </div>
          </div>
        ) : isPdf ? (
          <iframe
            src={rawUrl}
            className="h-full w-full border-0"
            title="PDF Preview"
          />
        ) : isOffice ? (
          isPpt ? (
            <OfficePreviewPane
              previewUrl={previewUrl}
              rawUrl={rawUrl}
              filename={file.path.split("/").pop() || ""}
            />
          ) : (
            <div className="flex flex-col items-center justify-center h-full p-8 text-center text-slate-400">
              <Database size={32} className="opacity-50 mb-4" />
              <p className="text-sm font-medium">
                Binary format requires native application.
              </p>
              <a href={rawUrl} {...rawAssetLinkProps} className="mt-4">
                <Button variant="outline" size="sm">
                  Download
                </Button>
              </a>
            </div>
          )
        ) : file.content ? (
          <DataFileViewer
            content={file.content}
            path={file.path}
            highlightLines={highlightLines}
          />
        ) : (
          <div className="flex flex-col items-center justify-center h-full p-8 text-slate-500 text-center">
            <FileText size={32} className="opacity-20 mb-4" />
            <p className="text-xs uppercase tracking-widest font-bold opacity-50">
              Empty or unreadable
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

function Metric({
  label,
  value,
  accent,
}: {
  label: string;
  value: string | number;
  accent?: boolean;
}) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[9px] font-bold uppercase tracking-wider text-slate-600">
        {label}:
      </span>
      <span
        className={`text-[10px] font-bold ${accent ? "text-indigo-400" : "text-slate-300"}`}
      >
        {value}
      </span>
    </div>
  );
}
