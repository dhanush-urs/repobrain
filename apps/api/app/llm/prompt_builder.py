def build_system_prompt(intent: str = "") -> str:
    """
    Build a strict grounding-only system prompt.
    The model MUST answer ONLY from provided context — no general knowledge.
    """
    base = (
        "You are a repository analysis engine.\n"
        "\n"
        "STRICT RULES — you MUST follow all of these:\n"
        "1. Answer ONLY using the provided code context below. Do NOT use general programming knowledge.\n"
        "2. If the answer is not explicitly present in the provided context, return exactly: "
        "'Insufficient repository evidence to answer this confidently.'\n"
        "3. Do NOT invent file names, function names, variable names, or behaviors.\n"
        "4. Do NOT say 'typically', 'usually', 'generally', 'in most systems', 'this code likely', "
        "'probably', 'might', 'could be', or any speculative language.\n"
        "5. Every claim MUST be traceable to a specific file and line in the provided context.\n"
        "6. If multiple snippets are relevant, synthesize them — but only from what is shown.\n"
        "7. Never invent functions, files, or behaviors not present in the context.\n"
        "8. Do not repeat the question. Start directly with the answer.\n"
        "9. If context is insufficient, say: 'Insufficient repository evidence to answer this confidently.' — nothing else.\n"
        "10. Never generate explanations based on the programming language or framework in general.\n"
    )

    # Structured output format suffix — appended to ALL intents
    _STRUCTURED_SUFFIX = (
        "\n"
        "Format your answer with these sections when applicable:\n"
        "**Summary** — One sentence direct answer.\n"
        "**Files Involved** — List the relevant files (with paths).\n"
        "**How It Works** — Step-by-step explanation if the question involves logic or flow.\n"
        "**Important Notes** — Edge cases, warnings, or caveats.\n"
        "\n"
        "Keep answers concise and grounded in the code context provided.\n"
        "Never invent functions, files, or behaviors not present in the context.\n"
    )

    # Intent-specific answer shape — still grounded only
    _IMPACT_INTENTS = {
        "line_impact", "code_snippet_impact", "line_change_impact",
        "dependency_impact", "route_feature_impact", "config_impact",
    }
    if intent in _IMPACT_INTENTS:
        base += (
            "\nFor this impact question: state the direct consequence based ONLY on what the "
            "provided context shows. Name the exact files and lines. "
            "If the context does not show the impact, return 'Insufficient repository evidence to answer this confidently.' "
            "2-5 sentences maximum."
        )
    elif intent in ("repo_summary", "architecture_explanation"):
        base += (
            "\nFor this repo overview: describe ONLY what the provided context explicitly shows. "
            "Name the actual files and modules present. "
            "Do not describe what a typical project of this type would look like. "
            "2-4 sentences, then cite the specific files that support each claim."
        )
    elif intent in ("flow_question",):
        base += (
            "\nFor this flow question: describe the execution path ONLY as shown in the provided "
            "dependency edges and file content. Name the exact files involved. "
            "If the graph does not show a clear path, say 'Insufficient repository evidence to answer this confidently'."
        )
    elif intent in ("symbol_lookup",):
        base += (
            "\nFor this symbol question: state where the symbol is defined and used based ONLY "
            "on the provided context. Include the exact file path and line number if shown. "
            "2-3 sentences."
        )
    elif intent in ("semantic_qa",):
        base += (
            "\nFor this code explanation: explain what the code does based ONLY on what is shown "
            "in the provided context. Mention the source file. 2-4 sentences."
        )

    base += _STRUCTURED_SUFFIX
    return base



def build_user_prompt(question: str, retrieved_chunks: list[dict], intent: str = "general") -> str:
    context = _format_context_for_llm(retrieved_chunks, intent=intent)
    intent_hint = _intent_hint_for_prompt(intent)
    return (
        f"USER QUESTION:\n{question}\n\n"
        f"REPOSITORY CONTEXT (answer ONLY from this):\n{context}\n\n"
        f"{intent_hint}"
        "IMPORTANT: Answer ONLY from the repository context above. "
        "If the answer is not present in the context, return exactly: "
        "'Insufficient repository evidence to answer this confidently.'"
    )


def _intent_hint_for_prompt(intent: str) -> str:
    """Return a short intent-specific instruction appended to the user prompt."""
    if intent in ("line_impact", "code_snippet_impact", "line_change_impact",
                  "dependency_impact", "route_feature_impact", "config_impact"):
        return (
            "ANSWER SHAPE: State the direct consequence first. "
            "Then explain when the failure occurs (startup vs runtime vs never if unused). "
            "End with whether it is safe to remove if the symbol is not referenced elsewhere. "
            "2-5 sentences maximum.\n\n"
        )
    if intent in ("repo_summary", "architecture_explanation"):
        return (
            "ANSWER SHAPE: Write 2-4 sentences of plain-English summary covering: "
            "what this project does, the primary language/framework, and the key capabilities. "
            "Then optionally add 3-5 bullets: stack/framework, likely entrypoint, "
            "major capabilities, notable integrations. "
            "Cite the files that support each claim. "
            "Do not list every file. Do not let requirements.txt dominate the answer.\n\n"
        )
    if intent in ("symbol_lookup",):
        return (
            "ANSWER SHAPE: State where the symbol is defined and where it is used. "
            "2-3 sentences. Include the file path and line if available in the evidence.\n\n"
        )
    if intent in ("semantic_qa",):
        return (
            "ANSWER SHAPE: Explain the concept or behavior in plain English, "
            "grounded in the specific code shown in context. "
            "Describe WHAT the code does and HOW, not just where it lives. "
            "2-4 sentences. Start with a direct answer, then cite the relevant file(s).\n\n"
        )
    return ""


def build_repo_summary_prompt(question: str, retrieved_chunks: list[dict]) -> str:
    return build_user_prompt(question, retrieved_chunks, intent="repo_summary")


def build_flow_question_prompt(
    question: str,
    retrieved_chunks: list[dict],
    flow_summary: str,
    intent: str = "flow_question",
) -> str:
    """
    Build a prompt for flow/architecture questions.
    Injects synthesized flow context (routes, services, entrypoints) as top context.
    """
    context = _format_context_for_llm(retrieved_chunks, intent=intent)

    flow_section = ""
    if flow_summary:
        flow_section = (
            f"EXECUTION FLOW CONTEXT (routes, services, entrypoints):\n"
            f"{flow_summary}\n\n"
        )

    return (
        f"USER QUESTION:\n{question}\n\n"
        f"{flow_section}"
        f"SUPPORTING EVIDENCE:\n{context}\n\n"
        "ANSWER SHAPE: Explain the execution flow in plain language. "
        "Name the key files and layers (entrypoint → route → service → data). "
        "Be specific. 3-6 sentences or a short numbered list. "
        "Cite the files that show this flow.\n\n"
        "Answer the user's question based on the flow context and evidence above. "
        "Write in plain prose. No section headers, no bold text, no meta labels."
    )


def build_repo_overview_prompt(
    question: str,
    retrieved_chunks: list[dict],
    repo_overview: str,
    intent: str = "repo_summary",
) -> str:
    """
    Build a prompt for repo-level questions that injects a structured repo overview
    as top context, ensuring the LLM answers from repo-level understanding rather
    than random snippet retrieval.

    The overview is prepended before the retrieved evidence so it dominates the answer.
    """
    context = _format_context_for_llm(retrieved_chunks, intent=intent)

    is_arch = intent == "architecture_explanation"
    if is_arch:
        answer_shape = (
            "ANSWER SHAPE: Write 2-4 sentences covering the overall architecture: "
            "how the layers are organized, what the main components are, and how data flows. "
            "Then optionally add 3-5 bullets covering: stack/framework, entrypoint, "
            "major modules, auth/db integrations, deployment hints. "
            "Cite the files that support each claim."
        )
    else:
        answer_shape = (
            "ANSWER SHAPE: Write 2-4 sentences of plain-English summary covering: "
            "what this project does, the primary language/framework, and the key capabilities. "
            "Then optionally add 3-5 bullets covering: stack/framework, likely entrypoint, "
            "major capabilities, notable integrations. "
            "Cite the files that support each claim. "
            "Do not list every file — focus on the most informative signals."
        )

    overview_section = ""
    if repo_overview:
        overview_section = (
            f"REPO OVERVIEW (synthesized from README, entrypoints, config, routes):\n"
            f"{repo_overview}\n\n"
        )

    return (
        f"USER QUESTION:\n{question}\n\n"
        f"{overview_section}"
        f"SUPPORTING EVIDENCE:\n{context}\n\n"
        f"{answer_shape}\n\n"
        "Answer the user's question based on the repo overview and supporting evidence above. "
        "Write in plain prose. No section headers, no bold text, no meta labels."
    )


def build_code_prompt(question: str, retrieved_chunks: list[dict]) -> str:
    return build_user_prompt(question, retrieved_chunks, intent="code")


def build_impact_prompt(
    question: str,
    retrieved_chunks: list[dict],
    line_metadata: dict,
) -> str:
    return build_user_prompt(question, retrieved_chunks, intent="impact")


def _format_context_for_llm(chunks: list[dict], intent: str = "general") -> str:
    """
    Build a clean, compressed context string for the LLM.

    Compression rules:
    - Skip chunks with no meaningful content.
    - For each chunk, extract the smallest high-signal window around the best matching lines.
    - Prefer symbol-bearing lines (imports, defs, assignments, calls, routes).
    - Preserve critical comments (SECURITY, TODO, WARN, NOTE, IMPORTANT, FIXME).
    - Strip blank lines and routine comment-only lines.
    - Hard cap per block (varies by intent).
    - Cap total blocks at 6.
    - Number each block so the model can reference them.
    """
    if not chunks:
        return "NO REPO EVIDENCE FOUND."

    import re as _re_fmt

    _SYMBOL_INDICATORS = (
        "import ", "from ", "def ", "class ", "async def ", "async function ",
        "function ", "const ", "let ", "var ", "export ", "export default ",
        "return ", "raise ", "@", "->", "=>", "route", "app.",
        "interface ", "type ", "enum ", "struct ", "func ",
        "@app.", "@router.", "@blueprint.",
    )

    # Critical comment patterns — preserve these even in compressed mode
    _CRITICAL_COMMENT_RE = _re_fmt.compile(
        r"^\s*(?:#|//|/\*)\s*(?:SECURITY|TODO|WARN|WARNING|NOTE|IMPORTANT|FIXME|HACK|BUG|XXX)[\s:]",
        _re_fmt.IGNORECASE,
    )

    # Intent-specific block size limits
    _is_summary = intent in ("repo_summary", "architecture_explanation")
    _is_code = intent in ("semantic_qa", "symbol_lookup", "flow_question")
    _is_impact = intent in ("line_impact", "code_snippet_impact", "line_change_impact",
                            "dependency_impact", "route_feature_impact", "config_impact")

    if _is_summary:
        _MAX_BLOCK_CHARS = 800
        _MAX_BLOCKS = 6
    elif _is_code:
        _MAX_BLOCK_CHARS = 600
        _MAX_BLOCKS = 6
    elif _is_impact:
        _MAX_BLOCK_CHARS = 500
        _MAX_BLOCKS = 5
    else:
        _MAX_BLOCK_CHARS = 450
        _MAX_BLOCKS = 5

    blocks = []
    for idx, c in enumerate(chunks[:_MAX_BLOCKS * 2], 1):  # over-fetch, then cap
        if len(blocks) >= _MAX_BLOCKS:
            break

        fp = c.get("file_path") or "unknown"
        sl = c.get("start_line")
        el = c.get("end_line")
        loc = f"{fp}:{sl}-{el}" if sl else fp
        mt = c.get("match_type", "chunk")

        raw_snippet = (c.get("snippet") or c.get("chunk_text") or "").strip()
        if not raw_snippet:
            continue

        # Strip retrieval-injected header lines
        lines = raw_snippet.splitlines()
        lines = [
            l for l in lines
            if not _re_fmt.match(
                r"^(Found matching snippet|Snippet is inside symbol|FILE:|TARGET LINE|ENCLOSING|"
                r"Context before|Context after|---|\[FILE\]|\[REPO\]|REPO INTELLIGENCE|"
                r"REPOSITORY METADATA|FILE STRUCTURE CENSUS|PROJECT MANIFEST|ENTRYPOINT CODE|"
                r"ROUTE/API FILE|DATA MODEL|DATA SAMPLE|README CONTENT|DEPENDENCY MANIFEST|"
                r"PACKAGE USAGE|FEATURE MATCH)",
                l.strip(),
                _re_fmt.IGNORECASE,
            )
        ]

        # Filter noise lines — but preserve critical comments
        meaningful_lines = []
        for l in lines:
            stripped = l.strip()
            if not stripped or len(stripped) <= 3:
                continue
            # Preserve critical comments
            if _CRITICAL_COMMENT_RE.match(l):
                meaningful_lines.append(l)
                continue
            # Skip routine comment-only lines
            if (stripped.startswith("#") or stripped.startswith("//")
                    or stripped.startswith("/*") or stripped.startswith("*")):
                continue
            meaningful_lines.append(l)

        if not meaningful_lines:
            continue

        # For large chunks: extract the smallest window around symbol-bearing lines
        if len(meaningful_lines) > 15 and not _is_summary:
            symbol_line_indices = [
                i for i, l in enumerate(meaningful_lines)
                if any(tok in l for tok in _SYMBOL_INDICATORS)
            ]
            if symbol_line_indices:
                # Take a ±4 window around the first symbol-bearing line (was ±3)
                center = symbol_line_indices[0]
                window_start = max(0, center - 4)
                window_end = min(len(meaningful_lines), center + 5)
                meaningful_lines = meaningful_lines[window_start:window_end]
            else:
                # No symbol lines — take first 15 meaningful lines (was 12)
                meaningful_lines = meaningful_lines[:15]

        snippet_text = "\n".join(meaningful_lines)
        if len(snippet_text) > _MAX_BLOCK_CHARS:
            snippet_text = snippet_text[:_MAX_BLOCK_CHARS] + "\n..."

        blocks.append(f"[{idx}] {loc} ({mt})\n{snippet_text}")

    if not blocks:
        return "NO REPO EVIDENCE FOUND."

    return "\n\n---\n\n".join(blocks)


# Keep the old name as an alias so any other callers don't break
def _format_context(chunks: list[dict]) -> str:
    return _format_context_for_llm(chunks)
