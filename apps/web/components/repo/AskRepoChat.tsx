"use client";

import React, { useState, useRef, useEffect } from "react";
import { SendHorizontal, Bot, User, Loader2 } from "lucide-react";
import { askRepo } from "@/lib/api";
import { CopyButton } from "@/components/common/CopyButton";

type Message = {
  role: "user" | "assistant";
  content: string;
  citations?: Array<{ file: string; snippet?: string }>;
};

type Props = {
  repoId: string;
};

export function AskRepoChat({ repoId }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const submit = async () => {
    const question = input.trim();
    if (!question || loading) return;

    setInput("");
    setMessages(prev => [...prev, { role: "user", content: question }]);
    setLoading(true);

    try {
      const result = await askRepo(repoId, { question, top_k: 8 });
      setMessages(prev => [
        ...prev,
        {
          role: "assistant" as const,
          content: result.answer || "No answer available.",
          // Map API citation shape (file_path) → internal Message citation shape (file)
          citations: (result.citations ?? []).map((c: any) => ({
            file: c.file_path ?? c.file ?? "",
            snippet: c.snippet ?? undefined,
          })),
        },
      ]);
    } catch {
      setMessages(prev => [
        ...prev,
        { role: "assistant", content: "Something went wrong. Please try again." },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleKey = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <div className="flex flex-col gap-4">
      {/* Message thread */}
      <div className="min-h-[300px] max-h-[520px] overflow-y-auto space-y-4 pr-1">
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center py-16 text-center text-muted gap-3">
            <Bot size={28} className="opacity-30" />
            <p className="text-[13px] font-medium">Ask anything about this repository.</p>
            <p className="text-[11px] opacity-60">
              Try: &quot;What does this repo do?&quot;, &quot;How is auth handled?&quot;, &quot;What are the main modules?&quot;
            </p>
          </div>
        )}

        {messages.map((msg, i) => (
          <div key={i} className={`flex gap-3 ${msg.role === "user" ? "flex-row-reverse" : "flex-row"}`}>
            <div className={`h-7 w-7 rounded-full flex items-center justify-center shrink-0 mt-0.5 ${
              msg.role === "user" ? "bg-info/20 text-info" : "bg-success/10 text-success"
            }`}>
              {msg.role === "user" ? <User size={13} /> : <Bot size={13} />}
            </div>

            <div className={`max-w-[80%] rounded-[6px] px-4 py-3 text-[13px] leading-relaxed ${
              msg.role === "user"
                ? "bg-white/[0.04] text-foreground"
                : "bg-white/[0.02] border border-border/50 text-foreground"
            }`}>
              {/* Markdown-aware message body */}
              <div className="space-y-2">
                {msg.content.split(/\n/).reduce<{ blocks: React.ReactNode[]; codeLines: string[]; inCode: boolean }>(
                  (acc, line) => {
                    if (line.startsWith("```")) {
                      if (acc.inCode) {
                        acc.blocks.push(
                          <pre
                            key={acc.blocks.length}
                            className="mt-1 mb-1 px-3 py-2 rounded-[4px] bg-black/30 border border-border/40 text-[11.5px] font-mono text-foreground/90 overflow-x-auto whitespace-pre"
                          >
                            {acc.codeLines.join("\n")}
                          </pre>
                        );
                        acc.codeLines = [];
                        acc.inCode = false;
                      } else {
                        acc.inCode = true;
                      }
                    } else if (acc.inCode) {
                      acc.codeLines.push(line);
                    } else {
                      const rendered = line
                        .replace(/`([^`]+)`/g, '<code class="px-1 py-0.5 rounded bg-black/20 font-mono text-[11px] text-foreground/90">$1</code>')
                        .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
                        .replace(/\*([^*]+)\*/g, '<em class="opacity-80">$1</em>');
                      if (/^[\-\*•]\s/.test(line)) {
                        acc.blocks.push(
                          <div key={acc.blocks.length} className="flex gap-2 items-start">
                            <span className="mt-1 h-1 w-1 rounded-full bg-muted/60 shrink-0" />
                            <span
                              className="text-[13px] leading-relaxed"
                              dangerouslySetInnerHTML={{ __html: rendered.replace(/^[\-\*•]\s/, "") }}
                            />
                          </div>
                        );
                      } else if (line.trim() === "") {
                        acc.blocks.push(<div key={acc.blocks.length} className="h-1" />);
                      } else {
                        acc.blocks.push(
                          <p
                            key={acc.blocks.length}
                            className="text-[13px] leading-relaxed"
                            dangerouslySetInnerHTML={{ __html: rendered }}
                          />
                        );
                      }
                    }
                    return acc;
                  },
                  { blocks: [], codeLines: [], inCode: false }
                ).blocks}
              </div>

              {/* Citations */}
              {msg.citations && msg.citations.length > 0 && (
                <div className="mt-3 pt-3 border-t border-border/30 space-y-1.5">
                  <p className="text-[10px] font-bold uppercase tracking-widest text-tertiary">Sources</p>
                  {msg.citations.map((c, ci) => (
                    <div key={ci} className="text-[11px] font-mono text-muted/80 truncate">
                      {c.file}
                    </div>
                  ))}
                </div>
              )}

              {/* Copy button for assistant messages */}
              {msg.role === "assistant" && msg.content !== "Something went wrong. Please try again." && (
                <div className="mt-2 flex justify-end">
                  <CopyButton text={msg.content} />
                </div>
              )}
            </div>
          </div>
        ))}

        {loading && (
          <div className="flex gap-3">
            <div className="h-7 w-7 rounded-full flex items-center justify-center shrink-0 mt-0.5 bg-success/10 text-success">
              <Bot size={13} />
            </div>
            <div className="rounded-[6px] px-4 py-3 bg-white/[0.02] border border-border/50">
              <Loader2 size={14} className="animate-spin text-muted" />
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Input bar */}
      <div className="flex items-end gap-2 rounded-[6px] border border-border/60 bg-white/[0.02] px-4 py-3 focus-within:border-info/40 transition-colors">
        <textarea
          rows={1}
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKey}
          placeholder="Ask a question about this codebase…"
          disabled={loading}
          className="flex-1 resize-none bg-transparent text-[13px] text-foreground placeholder:text-muted/50 outline-none leading-relaxed"
          style={{ maxHeight: "120px" }}
        />
        <button
          onClick={submit}
          disabled={loading || !input.trim()}
          className="h-7 w-7 rounded flex items-center justify-center text-info hover:bg-info/10 disabled:opacity-30 disabled:cursor-not-allowed transition-colors shrink-0"
        >
          <SendHorizontal size={15} />
        </button>
      </div>
    </div>
  );
}
