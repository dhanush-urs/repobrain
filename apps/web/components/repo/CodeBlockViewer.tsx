"use client";

import { useEffect, useRef } from "react";

type Props = {
  content: string;
  highlightLines?: number[];
};

// Extremely lightweight linear tokenizer for basic IDE syntax coloring (VSCode Dark+ inspired)
function tokenizeLine(line: string) {
  const tokens: React.ReactNode[] = [];
  let currentWord = "";

  const keywords = new Set([
    "const",
    "let",
    "var",
    "function",
    "return",
    "if",
    "else",
    "for",
    "while",
    "import",
    "export",
    "from",
    "class",
    "extends",
    "implements",
    "interface",
    "type",
    "async",
    "await",
    "switch",
    "case",
    "break",
    "default",
    "true",
    "false",
    "null",
    "undefined",
    "try",
    "catch",
    "finally",
    "throw",
    "new",
    "this",
    "typeof",
    "instanceof",
    "def",
    "class",
    "import",
    "from",
    "as",
    "pass",
    "and",
    "or",
    "not",
    "is",
  ]);

  const pushWord = () => {
    if (!currentWord) return;
    if (keywords.has(currentWord)) {
      tokens.push(
        <span key={tokens.length} className="text-[#569cd6]">
          {currentWord}
        </span>
      );
    } else if (/^[A-Z][a-zA-Z0-9]*$/.test(currentWord)) {
      tokens.push(
        <span key={tokens.length} className="text-[#4ec9b0]">
          {currentWord}
        </span>
      );
    } else if (/^\d+$/.test(currentWord)) {
      tokens.push(
        <span key={tokens.length} className="text-[#b5cea8]">
          {currentWord}
        </span>
      );
    } else {
      tokens.push(
        <span key={tokens.length} className="text-[#9cdcfe]">
          {currentWord}
        </span>
      );
    }
    currentWord = "";
  };

  let inString: string | null = null;
  let stringContent = "";

  // Handle full-line comments easily
  if (line.trim().startsWith("//") || line.trim().startsWith("#")) {
    return <span className="text-[#6a9955]">{line}</span>;
  }

  for (let i = 0; i < line.length; i++) {
    const char = line[i];

    if (inString) {
      stringContent += char;
      if (char === inString && line[i - 1] !== "\\") {
        tokens.push(
          <span key={tokens.length} className="text-[#ce9178]">
            {stringContent}
          </span>
        );
        inString = null;
        stringContent = "";
      }
      continue;
    }

    if (char === '"' || char === "'" || char === "`") {
      pushWord();
      inString = char;
      stringContent = char;
      continue;
    }

    if (/[a-zA-Z0-9_]/.test(char)) {
      currentWord += char;
    } else {
      pushWord();
      if (
        char === "(" ||
        char === ")" ||
        char === "{" ||
        char === "}" ||
        char === "[" ||
        char === "]"
      ) {
        tokens.push(
          <span key={tokens.length} className="text-[#ffd700]">
            {char}
          </span>
        );
      } else if (
        char === "=" ||
        char === "+" ||
        char === "-" ||
        char === "*" ||
        char === "/" ||
        char === ">" ||
        char === "<"
      ) {
        tokens.push(
          <span key={tokens.length} className="text-[#d4d4d4]">
            {char}
          </span>
        );
      } else {
        tokens.push(
          <span key={tokens.length} className="text-[#d4d4d4]">
            {char}
          </span>
        );
      }
    }
  }

  pushWord();
  if (inString) {
    // Unterminated string
    tokens.push(
      <span key={tokens.length} className="text-[#ce9178]">
        {stringContent}
      </span>
    );
  }

  return (
    <>
      {tokens.map((t, i) => (
        <span key={i}>{t}</span>
      ))}
    </>
  );
}

export function CodeBlockViewer({ content, highlightLines = [] }: Props) {
  const lines = content.split("\n");
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const firstMatchRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (
      highlightLines.length > 0 &&
      firstMatchRef.current &&
      scrollContainerRef.current
    ) {
      setTimeout(() => {
        const container = scrollContainerRef.current;
        const target = firstMatchRef.current;
        if (!container || !target) return;
        // Scroll ONLY inside the code container so sticky headers / outer viewport never jump
        const cRect = container.getBoundingClientRect();
        const tRect = target.getBoundingClientRect();
        const offset =
          tRect.top - cRect.top - cRect.height / 2 + tRect.height / 2;
        container.scrollBy({ top: offset, behavior: "smooth" });
      }, 100);
    }
  }, [highlightLines]);

  return (
    <div
      ref={scrollContainerRef}
      className="max-h-[72vh] overflow-auto rounded-lg border border-border/40 bg-slate-950 font-mono text-[13px] leading-relaxed shadow-inner"
    >
      <div className="min-w-fit w-full">
        {lines.map((line, index) => {
          const lineNo = index + 1;
          const isHighlighted = highlightLines.includes(lineNo);
          const isFirstHighlight =
            isHighlighted && highlightLines[0] === lineNo;

          return (
            <div
              key={index}
              ref={isFirstHighlight ? firstMatchRef : null}
              className={`flex w-full ${
                isHighlighted
                  ? "bg-indigo-500/10 border-l-[3px] border-l-indigo-500"
                  : "hover:bg-white/[0.02] border-l-[3px] border-l-transparent"
              }`}
            >
              <div
                className={`select-none shrink-0 w-12 text-right pr-4 py-0.5 border-r border-white/5 mr-4 opacity-50 ${
                  isHighlighted
                    ? "text-indigo-400 font-bold opacity-100 bg-indigo-500/5"
                    : "text-slate-500"
                }`}
              >
                {lineNo}
              </div>
              <div className="py-0.5 whitespace-pre pr-8">
                {tokenizeLine(line)}
                {line === "" && " "}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
