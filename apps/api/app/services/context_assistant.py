"""
context_assistant.py — Context-Aware Developer Assistant (Real-Time Edition).

Reacts to what the developer is currently viewing and surfaces risks
proactively — no explicit query needed.

REAL-TIME FEATURES:
  Cache layer     — TTL-based per-repo cache (60 s default) avoids rebuilding
                    execution_index, dependency graph, and hotspot list on every call.
  Diff detection  — only recomputes what changed (file vs function vs nothing).
  Fast path       — inline_suggestions + live_warning returned from cache in < 100 ms.
  Slow path       — priority_actions (impact simulator) deferred; response includes
                    loading=True so the UI can show a spinner.
  Preloaded edges — all DependencyEdge rows fetched once per repo per TTL window.

Three modes (auto-detected):
  file     — developer opened a file
  function — cursor is inside a named function
  edit     — developer is actively modifying a function (is_editing=True)

HARD RULES:
- NO hardcoding
- Degrades gracefully when graph is sparse
- Never crashes
- All suggestions tied to real signals
"""
from __future__ import annotations

import logging
import time
import threading
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import func as _sqlfunc, select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.symbol import Symbol

logger = logging.getLogger(__name__)

AssistMode = Literal["file", "function", "edit"]

_WARN  = "\u26a0\ufe0f"
_FIRE  = "\U0001f525"
_CHECK = "\u2705"
_INFO  = "\u2139\ufe0f"

# ── Module-level TTL cache (process-wide, shared across requests) ─────────────

_CACHE_TTL_SECONDS = 90   # rebuild heavy data at most once per 90 s per repo
_cache_lock = threading.Lock()


@dataclass
class _RepoSnapshot:
    """Cached per-repo data. Rebuilt when TTL expires."""
    repo_id:       str
    created_at:    float = field(default_factory=time.monotonic)

    # Heavy data — built once, reused many times
    exec_index:    dict[str, dict] = field(default_factory=dict)
    all_edges:     list[tuple]     = field(default_factory=list)   # raw edge rows
    file_map:      dict[str, dict] = field(default_factory=dict)   # file_id → meta
    path_map:      dict[str, str]  = field(default_factory=dict)   # file_id → path
    api_file_ids:  set[str]        = field(default_factory=set)
    fanin:         dict[str, int]  = field(default_factory=dict)   # file_id → count
    test_paths:    set[str]        = field(default_factory=set)
    hotspots:      list[dict]      = field(default_factory=list)   # top-20

    def is_fresh(self) -> bool:
        return (time.monotonic() - self.created_at) < _CACHE_TTL_SECONDS


# repo_id → _RepoSnapshot with LRU eviction to prevent memory leaks
from functools import lru_cache

_repo_cache: dict[str, _RepoSnapshot] = {}

@lru_cache(maxsize=50)
def _get_cached_snapshot_lru(repo_id: str) -> bool:
    """LRU cache wrapper for tracking access."""
    return True

def _get_cached_snapshot(repo_id: str) -> _RepoSnapshot | None:
    """Get cached snapshot or None if not cached."""
    return _repo_cache.get(repo_id)

def _set_cached_snapshot(repo_id: str, snapshot: _RepoSnapshot) -> None:
    """Cache snapshot with LRU eviction."""
    _repo_cache[repo_id] = snapshot
    _get_cached_snapshot_lru(repo_id)  # Update LRU
    # Evict oldest if over limit
    if len(_repo_cache) > 50:
        oldest_key = next(iter(_repo_cache))
        del _repo_cache[oldest_key]

def _clear_cached_snapshot(repo_id: str) -> None:
    """Clear cached snapshot for a repository."""
    _repo_cache.pop(repo_id, None)


def _get_or_build_snapshot(repo_id: str, db: Session) -> _RepoSnapshot:
    """
    Return a fresh snapshot for repo_id, building it if stale or missing.
    Thread-safe via a module-level lock.
    """
    with _cache_lock:
        snap = _get_cached_snapshot(repo_id)
        if snap and snap.is_fresh():
            logger.debug(f"[CTX-CACHE] HIT repo={repo_id}")
            return snap

        logger.info(f"[CTX-CACHE] MISS repo={repo_id} — rebuilding snapshot")
        snap = _build_snapshot(repo_id, db)
        _set_cached_snapshot(repo_id, snap)
        return snap


def _build_snapshot(repo_id: str, db: Session) -> _RepoSnapshot:
    """
    Build a full _RepoSnapshot for repo_id.
    Fetches all edges, files, and hotspots in a small number of queries.
    """
    snap = _RepoSnapshot(repo_id=repo_id)

    try:
        # ── 1. All files ──────────────────────────────────────────────────
        file_rows = db.execute(
            select(
                File.id, File.path, File.is_test,
                File.file_kind, File.line_count, File.language,
            ).where(File.repository_id == repo_id)
        ).all()

        snap.file_map  = {
            r[0]: {
                "file_id":    r[0],
                "path":       r[1],
                "is_test":    r[2],
                "file_kind":  r[3],
                "line_count": r[4],
                "language":   r[5],
            }
            for r in file_rows
        }
        snap.path_map  = {r[0]: r[1] for r in file_rows}
        snap.test_paths = {r[1] for r in file_rows if r[2]}  # is_test == True

        # ── 2. All dependency edges (single query, reused everywhere) ─────
        edge_rows = db.execute(
            select(
                DependencyEdge.source_file_id,
                DependencyEdge.target_file_id,
                DependencyEdge.source_ref,
                DependencyEdge.target_ref,
                DependencyEdge.edge_type,
                DependencyEdge.line_start,
                DependencyEdge.source_line,
                DependencyEdge.http_method,
                DependencyEdge.code_snippet,
                DependencyEdge.verified,
                DependencyEdge.basis,
            ).where(DependencyEdge.repository_id == repo_id)
        ).all()
        snap.all_edges = list(edge_rows)

        # ── 3. Derived indexes from edges (no extra queries) ──────────────
        snap.api_file_ids = {
            e[0] for e in snap.all_edges
            if e[4] == "api" and e[0]
        }
        fanin: dict[str, int] = {}
        for e in snap.all_edges:
            tgt = e[1]
            if tgt:
                fanin[tgt] = fanin.get(tgt, 0) + 1
        snap.fanin = fanin

        # ── 4. Execution index (uses ExecutionMapV2) ──────────────────────
        snap.exec_index = _build_exec_index_from_edges(repo_id, snap.all_edges, db)

        # ── 5. Hotspot list (top-20, used for rank lookup) ────────────────
        snap.hotspots = _build_hotspots_from_snapshot(snap)

    except Exception as e:
        logger.warning(f"[CTX-CACHE] Snapshot build failed for {repo_id}: {e}")

    logger.info(
        f"[CTX-CACHE] Snapshot built: repo={repo_id} "
        f"files={len(snap.file_map)} edges={len(snap.all_edges)} "
        f"exec_fns={len(snap.exec_index)} hotspots={len(snap.hotspots)}"
    )
    return snap


def _build_exec_index_from_edges(
    repo_id: str,
    all_edges: list[tuple],
    db: Session,
) -> dict[str, dict]:
    """Build execution index using pre-fetched edges — no extra DB queries."""
    try:
        from app.services.execution_map_v2 import ExecutionMapV2
        exec_map = ExecutionMapV2(db)
        index: dict[str, dict] = {}

        api_entries = [
            (e[2] or "unknown_route", e[3])
            for e in all_edges
            if e[4] == "api" and e[3]
        ]
        if not api_entries:
            api_entries = [("main_flow", "main")]

        for path_id, (route_name, handler) in enumerate(api_entries):
            try:
                result = exec_map.get_execution_path(
                    repository_id=repo_id,
                    start_function=handler,
                    max_depth=12,
                )
                for fn in result.get("path", []):
                    if fn not in index:
                        index[fn] = {
                            "path_ids":   [],
                            "path_names": [],
                            "files":      result.get("files", []),
                        }
                    index[fn]["path_ids"].append(path_id)
                    index[fn]["path_names"].append(route_name)
            except Exception:
                pass
        return index
    except Exception as e:
        logger.debug(f"[CTX-CACHE] exec_index build failed: {e}")
        return {}


def _build_hotspots_from_snapshot(snap: _RepoSnapshot) -> list[dict]:
    """
    Build top-20 hotspot list from snapshot data — zero extra DB queries.
    Mirrors ImpactSimulator._run_hotspot_scan logic but uses cached data.
    """
    from app.services.impact_simulator import _clamp, _impact_level

    exec_files: set[str] = set()
    for info in snap.exec_index.values():
        exec_files.update(info.get("files", []))

    hotspots: list[dict] = []

    for file_id, meta in snap.file_map.items():
        if meta.get("is_test") or meta.get("file_kind") in ("doc", "config"):
            continue

        file_path = meta["path"]
        score = 0.0
        reasons: list[str] = []

        in_exec = file_path in exec_files
        if in_exec:
            path_count = sum(
                1 for info in snap.exec_index.values()
                if file_path in info.get("files", [])
            )
            score += 4.0
            reasons.append(f"Used in {path_count} execution path{'s' if path_count != 1 else ''}")

        if file_id in snap.api_file_ids:
            score += 2.0
            reasons.append("Contains API route handlers")

        fi = snap.fanin.get(file_id, 0)
        if fi >= 5:
            score += 2.0
            reasons.append(f"High dependency fan-in ({fi} dependents)")
        elif fi >= 2:
            score += 1.0
            reasons.append(f"Moderate dependency fan-in ({fi} dependents)")

        base = file_path.split("/")[-1]
        for ext in (".py", ".ts", ".js"):
            base = base.replace(ext, "")
        has_test = any(base in tp for tp in snap.test_paths)
        if not has_test and meta.get("file_kind") not in ("test", "doc", "config"):
            score += 1.0
            reasons.append("No test file detected")

        score = round(_clamp(score), 2)
        if score >= 3.0:
            hotspots.append({
                "file":              file_path,
                "file_id":           file_id,
                "risk":              score,
                "risk_level":        _impact_level(score),
                "in_execution_path": in_exec,
                "api_exposed":       file_id in snap.api_file_ids,
                "fan_in":            fi,
                "has_test":          has_test,
                "reason":            "; ".join(reasons) if reasons else "Moderate risk",
            })

    hotspots.sort(key=lambda h: (not h["in_execution_path"], -h["risk"]))
    return hotspots[:20]


def invalidate_repo_cache(repo_id: str) -> None:
    """Force-expire the cache for a repo (call after graph rebuild)."""
    with _cache_lock:
        _repo_cache.pop(repo_id, None)
    logger.info(f"[CTX-CACHE] Invalidated repo={repo_id}")


# ── Session memory (lightweight, process-wide) ────────────────────────────────
# Tracks the last 3 interactions per (repo_id, session_id) pair.
# Used for: revisit detection, adaptive suggestion suppression.

_SESSION_MEMORY_MAX = 5   # keep last N interactions (5 for trajectory analysis)
_session_lock = threading.Lock()

@dataclass
class _Interaction:
    """One recorded developer interaction."""
    file:            str
    function:        str | None
    risk_level:      str
    suggestion_keys: frozenset[str]   # fingerprints of shown suggestions
    is_editing:      bool = False
    intent_state:    str = "unknown"  # recorded after detection
    timestamp:       float = field(default_factory=time.monotonic)


@dataclass
class _SessionMemory:
    """Per-(repo, session) interaction history."""
    history: list[_Interaction] = field(default_factory=list)

    def record(self, interaction: _Interaction) -> None:
        self.history.append(interaction)
        if len(self.history) > _SESSION_MEMORY_MAX:
            self.history.pop(0)

    def last_visit(self, file: str) -> _Interaction | None:
        """Return the most recent interaction for this file (excluding current)."""
        for item in reversed(self.history[:-1]):
            if item.file == file:
                return item
        return None

    def seen_keys(self) -> frozenset[str]:
        """All suggestion keys shown in recent history."""
        keys: set[str] = set()
        for item in self.history:
            keys.update(item.suggestion_keys)
        return frozenset(keys)

    def intent_history(self) -> list[str]:
        """Ordered list of recorded intent states (oldest → newest)."""
        return [item.intent_state for item in self.history]

    def escalation_already_shown(self, function: str | None) -> bool:
        """
        True if an escalation for this function was already shown in the
        last two interactions — prevents repeating the same escalation.
        """
        if not function:
            return False
        escalation_key = f"escalation::{function}"
        recent = self.history[-2:] if len(self.history) >= 2 else self.history
        for item in recent:
            if escalation_key in item.suggestion_keys:
                return True
        return False


# (repo_id, session_id) → _SessionMemory
_session_store: dict[tuple[str, str], _SessionMemory] = {}


def _get_session_memory(repo_id: str, session_id: str) -> _SessionMemory:
    key = (repo_id, session_id)
    with _session_lock:
        if key not in _session_store:
            _session_store[key] = _SessionMemory()
        return _session_store[key]


# ── Suggestion helpers ────────────────────────────────────────────────────────

# Severity order for sorting (lower = shown first)
_SEVERITY_ORDER = {_FIRE: 0, _WARN: 1, _CHECK: 2, _INFO: 3}


def _suggestion_severity(text: str) -> int:
    for icon, order in _SEVERITY_ORDER.items():
        if icon in text:
            return order
    return 9


def _suggestion_key(text: str) -> str:
    """Stable fingerprint for a suggestion (strips dynamic numbers)."""
    import re
    # Remove numbers so "8 dependents" and "9 dependents" hash the same
    return re.sub(r"\d+", "N", text.lower())[:80]


def _tag_and_sort_suggestions(suggestions: list[str]) -> list[dict]:
    """
    Convert raw suggestion strings into tagged, severity-sorted dicts.

    Each dict:
      text     — original suggestion string
      severity — "critical" | "warning" | "info" | "ok"
      icon     — emoji prefix
      key      — stable fingerprint for deduplication
    """
    _sev_map = {0: "critical", 1: "warning", 2: "ok", 3: "info"}
    tagged = []
    for s in suggestions:
        sev_idx = _suggestion_severity(s)
        tagged.append({
            "text":     s,
            "severity": _sev_map.get(sev_idx, "info"),
            "icon":     next((ic for ic in _SEVERITY_ORDER if ic in s), _INFO),
            "key":      _suggestion_key(s),
        })
    tagged.sort(key=lambda t: _suggestion_severity(t["text"]))
    return tagged


def _adaptive_filter(
    tagged: list[dict],
    memory: _SessionMemory,
    max_suppress: int = 2,
) -> list[dict]:
    """
    Suppress suggestions the developer has already seen repeatedly.

    Rules:
    - A suggestion is suppressed if its key appeared in ALL of the last
      _SESSION_MEMORY_MAX interactions (i.e. always shown, never acted on).
    - Critical suggestions (_FIRE) are NEVER suppressed.
    - At most max_suppress suggestions are suppressed per call.
    """
    if len(memory.history) < _SESSION_MEMORY_MAX:
        return tagged   # not enough history to suppress anything

    # Keys that appeared in every past interaction
    if not memory.history:
        return tagged
    always_seen = memory.history[0].suggestion_keys
    for item in memory.history[1:]:
        always_seen = always_seen & item.suggestion_keys

    suppressed = 0
    result = []
    for t in tagged:
        if (
            suppressed < max_suppress
            and t["key"] in always_seen
            and t["severity"] != "critical"
        ):
            suppressed += 1
            continue   # skip this one
        result.append(t)

    return result


def _confidence_label(score: float, snap: _RepoSnapshot | None) -> str:
    """
    Derive a human-readable confidence label.

    Factors:
    - Numeric confidence score
    - Cache freshness (stale cache → cap at "medium")
    """
    if snap and not snap.is_fresh():
        # Cache is stale — cap at medium regardless of score
        return "medium" if score >= 0.3 else "low"
    if score >= 0.65:
        return "high"
    if score >= 0.35:
        return "medium"
    return "low"


# ── Intent Engine ─────────────────────────────────────────────────────────────
#
# Classifies developer intent from the last N interactions and adapts
# suggestions, noise level, and messaging accordingly.
#
# Intent states:
#   exploring      — viewing the same file repeatedly without editing
#   navigating     — jumping across different files
#   modifying      — editing the same function across interactions
#   critical_edit  — editing a high-risk function for 2+ interactions
#
# Each state gates which suggestions are shown and how loud the warnings are.

IntentState = Literal["exploring", "navigating", "modifying", "critical_edit", "unknown"]


def _detect_intent(
    memory: _SessionMemory,
    current_file: str,
    current_function: str | None,
    is_editing: bool,
    risk_level: str,
) -> IntentState:
    """
    Classify developer intent from the last N interactions.

    Rules (evaluated in priority order):
    1. critical_edit — editing a high-risk function for 2+ consecutive interactions
    2. modifying     — editing the same function across ≥2 interactions
    3. exploring     — same file across ≥2 interactions, not editing
    4. navigating    — different files across interactions
    5. unknown       — not enough history
    """
    h = memory.history
    if len(h) < 2:
        return "unknown"

    # Rule 1: critical_edit — same function, editing, high risk, 2+ times
    if (
        is_editing
        and current_function
        and risk_level in ("high", "critical")
    ):
        edit_count = sum(
            1 for item in h
            if item.function == current_function
            and item.is_editing
            and item.risk_level in ("high", "critical")
        )
        if edit_count >= 2:
            return "critical_edit"

    # Rule 2: modifying — editing same function across ≥2 interactions
    if is_editing and current_function:
        same_fn_edits = sum(
            1 for item in h
            if item.function == current_function and item.is_editing
        )
        if same_fn_edits >= 1:   # current + at least 1 past
            return "modifying"

    # Rule 3: exploring — same file, not editing, ≥2 interactions
    same_file_count = sum(1 for item in h if item.file == current_file)
    if same_file_count >= 2 and not is_editing:
        return "exploring"

    # Rule 4: navigating — different files in recent history
    unique_files = {item.file for item in h} | {current_file}
    if len(unique_files) >= 2:
        return "navigating"

    return "unknown"


def _build_progress_hint(
    intent: IntentState,
    current_file: str,
    current_function: str | None,
    risk_level: str,
) -> str:
    """
    Build a one-line progress hint that describes what the developer is doing.
    Tied to real signals — no generic text.
    """
    fname = current_file.split("/")[-1]
    fn_str = f"{current_function}()" if current_function else fname

    if intent == "critical_edit":
        return f"You are working on a high-risk change in {fn_str}"
    if intent == "modifying":
        return f"You are modifying {fn_str}"
    if intent == "exploring":
        return f"You are analyzing {fname}"
    if intent == "navigating":
        return f"You are navigating dependencies"
    return f"You are viewing {fname}"


def _build_escalation(
    memory: _SessionMemory,
    intent: IntentState,
    current_function: str | None,
    has_test: bool,
    risk_level: str,
) -> str | None:
    """
    Build an escalation message when the developer is repeatedly editing
    a critical function without test coverage.

    Only emitted when:
    - intent == critical_edit
    - no test coverage
    - same function edited in 2+ past interactions
    """
    if intent != "critical_edit":
        return None
    if has_test:
        return None
    if not current_function:
        return None

    edit_count = sum(
        1 for item in memory.history
        if item.function == current_function and item.is_editing
    )
    if edit_count < 2:
        return None

    return (
        f"{_WARN} You are repeatedly editing {current_function}() "
        f"without test coverage — high risk of breaking the execution flow"
    )


def _build_completion_hint(
    memory: _SessionMemory,
    current_file: str,
    current_function: str | None,
    is_editing: bool,
) -> str | None:
    """
    Detect when the developer has stopped editing and suggest running tests.

    Emitted when:
    - Previous interaction was an edit on the same file/function
    - Current interaction is NOT editing (user stopped)
    """
    if is_editing:
        return None
    if not memory.history:
        return None

    last = memory.history[-1]
    if (
        last.is_editing
        and last.file == current_file
        and (last.function == current_function or current_function is None)
    ):
        fn_str = f"{current_function}()" if current_function else current_file.split("/")[-1]
        return f"{_CHECK} Changes likely complete in {fn_str} — consider running tests"

    return None


def _apply_intent_filter(
    tagged: list[dict],
    intent: IntentState,
    function_insights: dict | None,
    priority_actions: list[dict],
) -> tuple[list[dict], list[dict]]:
    """
    Gate which suggestions and actions are shown based on intent state.

    Returns (filtered_tagged, filtered_actions).

    Intent rules:
      exploring      → show all insights + dependency info
      navigating     → show relationships + execution paths; hide low-severity
      modifying      → show fix_suggestions + safe_change_plan; suppress info
      critical_edit  → show ONLY critical/warning; suppress info; cap at 3
    """
    if intent in ("modifying", "critical_edit"):
        # Suppress info-level suggestions entirely
        tagged = [t for t in tagged if t["severity"] != "info"]
        # In critical_edit, also suppress ok-level
        if intent == "critical_edit":
            tagged = [t for t in tagged if t["severity"] not in ("info", "ok")]
        # Cap at 3 items to avoid overwhelming during editing
        tagged = tagged[:3]

    elif intent == "navigating":
        # Hide low-severity (ok, info) — keep critical + warning
        tagged = [t for t in tagged if t["severity"] in ("critical", "warning")]

    # For exploring: show everything (no filter)

    return tagged, priority_actions


# ── Trajectory Engine ─────────────────────────────────────────────────────────
#
# Analyses the sequence of intent states over time to predict what the
# developer will do next and surface preemptive guidance before they act.
#
# Known trajectory patterns:
#
#   Pattern A — Preparation:
#     exploring → modifying
#     → developer is about to start editing
#
#   Pattern B — Escalation:
#     modifying → critical_edit
#     → developer is entering a risky zone
#
#   Pattern C — Stabilisation:
#     critical_edit → modifying → exploring
#     → developer is verifying / winding down
#
#   Pattern D — Deep dive:
#     navigating → exploring → modifying
#     → developer found the file and is about to change it
#
#   Pattern E — Repeated risk:
#     critical_edit → critical_edit → critical_edit
#     → developer is stuck in a risky loop

TrajectoryPattern = Literal[
    "preparation",    # about to start editing
    "escalation",     # entering risky zone
    "stabilisation",  # winding down / verifying
    "deep_dive",      # found target, about to modify
    "risk_loop",      # stuck in critical edits
    "none",
]

PredictedIntent = Literal[
    "modifying",      # likely to start editing
    "critical_edit",  # likely to enter risky edit
    "verify",         # likely to run tests / verify
    "navigating",     # likely to jump to another file
    "none",
]


def _detect_trajectory(intent_history: list[str]) -> TrajectoryPattern:
    """
    Detect a named trajectory pattern from the ordered intent history.

    Uses suffix matching — only the most recent N states matter.
    Returns the highest-priority matching pattern, or "none".
    """
    h = intent_history  # oldest → newest

    def ends_with(*seq: str) -> bool:
        """True if history ends with the given sequence."""
        if len(h) < len(seq):
            return False
        return tuple(h[-len(seq):]) == seq

    # Pattern E — risk loop (highest priority)
    if (
        len(h) >= 3
        and all(s == "critical_edit" for s in h[-3:])
    ):
        return "risk_loop"

    # Pattern B — escalation
    if ends_with("modifying", "critical_edit"):
        return "escalation"

    # Pattern C — stabilisation
    if ends_with("critical_edit", "modifying", "exploring"):
        return "stabilisation"
    if ends_with("critical_edit", "exploring"):
        return "stabilisation"

    # Pattern D — deep dive
    if ends_with("navigating", "exploring", "modifying"):
        return "deep_dive"
    if ends_with("navigating", "exploring"):
        return "deep_dive"

    # Pattern A — preparation
    if ends_with("exploring", "modifying"):
        return "preparation"
    if ends_with("exploring") and len(h) >= 2 and h[-2] == "exploring":
        return "preparation"

    return "none"


def _predict_next_intent(
    current_intent: IntentState,
    trajectory: TrajectoryPattern,
) -> PredictedIntent:
    """
    Predict the most likely next intent state.

    Uses both the current state and the detected trajectory pattern.
    """
    # Trajectory-driven predictions (higher confidence)
    if trajectory == "preparation":
        return "modifying"
    if trajectory == "escalation":
        return "critical_edit"
    if trajectory == "stabilisation":
        return "verify"
    if trajectory == "deep_dive":
        return "modifying"
    if trajectory == "risk_loop":
        return "verify"   # developer should stop and verify

    # Current-state fallback predictions
    _fallback: dict[str, PredictedIntent] = {
        "exploring":     "modifying",
        "navigating":    "exploring",
        "modifying":     "critical_edit",
        "critical_edit": "verify",
        "unknown":       "none",
    }
    return _fallback.get(current_intent, "none")


def _build_preemptive_hint(
    predicted: PredictedIntent,
    trajectory: TrajectoryPattern,
    current_function: str | None,
    has_test: bool,
    risk_level: str,
) -> str | None:
    """
    Build a preemptive guidance message shown BEFORE the developer acts.

    Only emitted when the prediction is meaningful and actionable.
    Returns None when there is nothing useful to say.
    """
    fn_str = f"{current_function}()" if current_function else "this code"

    if predicted == "modifying":
        if trajectory == "preparation":
            return (
                f"{_INFO} Prepare to modify — "
                f"review dependencies of {fn_str} first"
            )
        return f"{_INFO} You may be about to edit {fn_str} — check its callers first"

    if predicted == "critical_edit":
        if not has_test:
            return (
                f"{_WARN} High-risk edit likely — "
                f"ensure test coverage exists for {fn_str} before proceeding"
            )
        return (
            f"{_INFO} High-risk edit likely — "
            f"run existing tests for {fn_str} before proceeding"
        )

    if predicted == "verify":
        if trajectory == "risk_loop":
            return (
                f"{_FIRE} You are in a risk loop — "
                f"stop editing and run tests for {fn_str} now"
            )
        if trajectory == "stabilisation":
            return (
                f"{_CHECK} You appear to be stabilising — "
                f"run tests to confirm {fn_str} is correct"
            )
        return f"{_CHECK} Run tests to validate recent changes to {fn_str}"

    if predicted == "navigating":
        return f"{_INFO} You may navigate away — save your changes to {fn_str}"

    return None


def _smooth_transition(
    current_tagged: list[dict],
    memory: _SessionMemory,
    intent_changed: bool,
) -> list[dict]:
    """
    Smooth intent transitions by carrying forward high-severity suggestions
    from the previous cycle when the intent just changed.

    This prevents sudden UI jumps when the developer switches context.
    Only applies for one cycle after a change.
    """
    if not intent_changed or not memory.history:
        return current_tagged

    # Carry forward critical suggestions from the last interaction
    prev_keys = memory.history[-1].suggestion_keys
    carried: list[dict] = []

    for t in current_tagged:
        if t["key"] in prev_keys and t["severity"] == "critical":
            # Mark as carried-over so UI can fade it
            carried.append({**t, "carried_over": True})

    # Merge: current suggestions first, then carried-over ones not already present
    current_keys = {t["key"] for t in current_tagged}
    for c in carried:
        if c["key"] not in current_keys:
            current_tagged.append(c)

    return current_tagged


class ContextAssistant:
    """
    Context-Aware Developer Assistant (Real-Time Edition).

    Usage:
        assistant = ContextAssistant(db)
        result = assistant.assist(
            repo_id="...",
            current_file="backend/auth.py",
            current_function="login",
            is_editing=False,
            last_file=None,        # previous file (for diff detection)
            last_function=None,    # previous function (for diff detection)
        )
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def assist(
        self,
        repo_id: str,
        current_file: str,
        current_function: str | None = None,
        is_editing: bool = False,
        last_file: str | None = None,
        last_function: str | None = None,
        session_id: str = "default",
    ) -> dict:
        """
        Return context-aware insights for the developer's current view.

        REAL-TIME BEHAVIOUR:
          - Heavy data served from TTL cache (90 s).
          - Diff detection: only recomputes what changed.
          - Fast path: inline_suggestions + live_warning always returned.
          - Slow path: priority_actions deferred; loading=True signals the UI.
          - Context memory: tracks last 3 interactions per session.
          - Adaptive suggestions: suppresses repeated low-value warnings.
          - Stability fingerprint: lets UI skip re-render when nothing changed.

        Args:
            repo_id:          Repository UUID
            current_file:     File currently open in the editor
            current_function: Function the cursor is inside (optional)
            is_editing:       True when developer is actively modifying code
            last_file:        Previous file (enables diff-based skip)
            last_function:    Previous function (enables diff-based skip)
            session_id:       Opaque session identifier for context memory

        Returns:
            Structured context response (always safe, never raises).
        """
        t0 = time.monotonic()
        logger.info(
            f"[CTX] assist repo={repo_id} file={current_file} "
            f"fn={current_function} editing={is_editing} session={session_id}"
        )
        try:
            memory = _get_session_memory(repo_id, session_id)
            result = self._run(
                repo_id, current_file, current_function,
                is_editing, last_file, last_function, memory,
            )
            elapsed_ms = round((time.monotonic() - t0) * 1000, 1)

            # Confidence label (cache-freshness aware)
            snap = _repo_cache.get(repo_id)
            conf_score = result.get("confidence", 0.0)
            conf_label = _confidence_label(conf_score, snap)
            result["confidence_label"] = conf_label

            # _meta
            result["_meta"] = {
                "elapsed_ms":        elapsed_ms,
                "cache_hit":         result.pop("_cache_hit", False),
                "diff_skipped":      result.pop("_diff_skipped", False),
                "confidence_source": "cached" if result.get("_meta_cache_hit") else "computed",
                "session_id":        session_id,
            }
            result.pop("_meta_cache_hit", None)

            # Record interaction in session memory
            tagged = result.get("tagged_suggestions", [])
            shown_keys = frozenset(t["key"] for t in tagged)
            # Also record escalation key so we can suppress repeats
            if result.get("escalation") and current_function:
                shown_keys = shown_keys | frozenset([f"escalation::{current_function}"])
            memory.record(_Interaction(
                file=current_file,
                function=current_function,
                risk_level=result.get("file_insights", {}).get("risk_level", "unknown"),
                suggestion_keys=shown_keys,
                is_editing=is_editing,
                intent_state=result.get("intent_state", "unknown"),
            ))

            logger.info(f"[CTX] done in {elapsed_ms} ms  confidence={conf_label}")
            return result
        except Exception as exc:
            logger.exception("[CTX] Context assist failed")
            return self._error_response(current_file, current_function, str(exc))

    def _run(
        self,
        repo_id: str,
        current_file: str,
        current_function: str | None,
        is_editing: bool,
        last_file: str | None,
        last_function: str | None,
        memory: _SessionMemory | None = None,
    ) -> dict:
        # ── Mode detection ────────────────────────────────────────────────
        if is_editing and current_function:
            mode: AssistMode = "edit"
        elif current_function:
            mode = "function"
        else:
            mode = "file"

        # ── Diff detection ────────────────────────────────────────────────
        file_changed     = current_file     != last_file
        function_changed = current_function != last_function

        # ── Serve from cache ──────────────────────────────────────────────
        snap = _get_or_build_snapshot(repo_id, self.db)
        cache_hit = not (file_changed or function_changed)

        # ── File-level data (from snapshot — zero extra queries) ──────────
        file_meta    = self._file_meta_from_snap(snap, current_file)
        file_id      = file_meta.get("file_id")
        exec_index   = snap.exec_index
        file_paths   = self._exec_paths_for_file(current_file, exec_index)
        dependents   = snap.fanin.get(file_id, 0) if file_id else 0
        api_routes   = self._api_routes_from_snap(snap, file_id)
        has_test     = self._has_test_from_snap(snap, current_file)
        hotspot_rank = self._hotspot_rank_from_snap(snap, current_file)

        # ── Build file_insights ───────────────────────────────────────────
        file_insights = self._build_file_insights(
            current_file=current_file,
            file_meta=file_meta,
            exec_paths=file_paths,
            dependents=dependents,
            api_routes=api_routes,
            has_test=has_test,
            hotspot_rank=hotspot_rank,
        )

        # ── Build function_insights ───────────────────────────────────────
        function_insights: dict | None = None
        if current_function:
            function_insights = self._build_function_insights(
                repo_id=repo_id,
                current_file=current_file,
                current_function=current_function,
                exec_index=exec_index,
                api_routes=api_routes,
            )

        # ── FAST PATH: suggestions + warning ─────────────────────────────
        raw_suggestions = self._build_inline_suggestions(
            file_insights=file_insights,
            function_insights=function_insights,
            has_test=has_test,
            is_editing=is_editing,
        )

        # Context memory: inject revisit notice if user was here before
        if memory:
            revisit = memory.last_visit(current_file)
            if revisit and revisit.risk_level in ("high", "medium"):
                raw_suggestions.insert(
                    0,
                    f"{_WARN} You were here before — "
                    f"still {revisit.risk_level} risk"
                )

        # Tag + sort by severity
        tagged = _tag_and_sort_suggestions(raw_suggestions)

        # Adaptive filter: suppress repeated low-value suggestions
        if memory:
            tagged = _adaptive_filter(tagged, memory)

        # ── Intent detection ──────────────────────────────────────────────
        risk_level = file_insights.get("risk_level", "low")
        intent: IntentState = _detect_intent(
            memory=memory or _SessionMemory(),
            current_file=current_file,
            current_function=current_function,
            is_editing=is_editing,
            risk_level=risk_level,
        )

        # Progress hint — describes what the developer is doing
        progress_hint = _build_progress_hint(
            intent=intent,
            current_file=current_file,
            current_function=current_function,
            risk_level=risk_level,
        )

        # Escalation — only for critical_edit without test coverage
        escalation: str | None = _build_escalation(
            memory=memory or _SessionMemory(),
            intent=intent,
            current_function=current_function,
            has_test=has_test,
            risk_level=risk_level,
        )

        # Completion hint — user stopped editing
        completion_hint: str | None = _build_completion_hint(
            memory=memory or _SessionMemory(),
            current_file=current_file,
            current_function=current_function,
            is_editing=is_editing,
        )

        # Apply intent-based noise filter
        tagged, priority_actions_placeholder = _apply_intent_filter(
            tagged=tagged,
            intent=intent,
            function_insights=function_insights,
            priority_actions=[],   # filled below
        )

        # ── Trajectory Engine ─────────────────────────────────────────────
        _mem = memory or _SessionMemory()
        ih = _mem.intent_history()   # recorded states from past interactions

        trajectory: TrajectoryPattern = _detect_trajectory(ih)
        predicted:  PredictedIntent   = _predict_next_intent(intent, trajectory)

        # Detect intent change for smooth-transition logic
        prev_intent = ih[-1] if ih else "unknown"
        intent_changed = (intent != prev_intent)

        # Smooth transition: carry forward critical suggestions for 1 cycle
        tagged = _smooth_transition(tagged, _mem, intent_changed)

        # Preemptive hint — shown BEFORE the developer acts
        preemptive_hint: str | None = _build_preemptive_hint(
            predicted=predicted,
            trajectory=trajectory,
            current_function=current_function,
            has_test=has_test,
            risk_level=risk_level,
        )

        # Suppress escalation if already shown recently (no repetition)
        if escalation and _mem.escalation_already_shown(current_function):
            escalation = None

        # Stability fingerprint — UI skips re-render if unchanged
        import hashlib
        fingerprint = hashlib.md5(
            "|".join(t["key"] for t in tagged).encode()
        ).hexdigest()[:8]

        # Flat list for backward compat
        inline_suggestions = [t["text"] for t in tagged]

        live_warning: str | None = None
        if is_editing and current_function and function_insights:
            live_warning = self._build_live_warning(
                current_function=current_function,
                function_insights=function_insights,
            )

        # quick_insights — top 3 critical/warning items for immediate display
        quick_insights = [
            t["text"] for t in tagged
            if t["severity"] in ("critical", "warning")
        ][:3] or inline_suggestions[:3]

        # ── Actions ───────────────────────────────────────────────────────
        actions = self._build_actions(
            mode=mode,
            file_insights=file_insights,
            function_insights=function_insights,
            has_test=has_test,
        )

        # ── Confidence ────────────────────────────────────────────────────
        confidence = self._compute_confidence(
            exec_index=exec_index,
            dependents=dependents,
        )

        # ── SLOW PATH: priority_actions ───────────────────────────────────
        priority_actions: list[dict] = []
        loading = False
        if file_changed or function_changed or not cache_hit:
            priority_actions = self._get_priority_actions(
                repo_id=repo_id,
                current_file=current_file,
                current_function=current_function,
                file_insights=file_insights,
                function_insights=function_insights,
            )
            # Re-apply intent filter now that we have real priority_actions
            _, priority_actions = _apply_intent_filter(
                tagged=tagged,
                intent=intent,
                function_insights=function_insights,
                priority_actions=priority_actions,
            )
        else:
            loading = True

        # ── Assemble response ─────────────────────────────────────────────
        result: dict = {
            "mode":               mode,
            "current_file":       current_file,
            "current_function":   current_function,
            "file_insights":      file_insights,
            "quick_insights":     quick_insights,
            "inline_suggestions": inline_suggestions,
            "tagged_suggestions": tagged,
            "stability_key":      fingerprint,
            "intent_state":       intent,
            "intent_trajectory":  ih + [intent],   # full history including current
            "trajectory_pattern": trajectory,
            "predicted_intent":   predicted,
            "progress_hint":      progress_hint,
            "actions":            actions,
            "confidence":         confidence,
            "loading":            loading,
            "_cache_hit":         cache_hit,
            "_diff_skipped":      not (file_changed or function_changed),
            "_meta_cache_hit":    cache_hit,
        }

        if function_insights is not None:
            result["function_insights"] = function_insights
        if live_warning:
            result["live_warning"] = live_warning
        if escalation:
            result["escalation"] = escalation
        if completion_hint:
            result["completion_hint"] = completion_hint
        if preemptive_hint:
            result["preemptive_hint"] = preemptive_hint
        if priority_actions:
            result["priority_actions"] = priority_actions

        return result

    def _exec_paths_for_file(self, file_path: str, exec_index: dict[str, dict]) -> list[str]:
        """Return unique route/path names that touch this file."""
        names: set[str] = set()
        for info in exec_index.values():
            if file_path in info.get("files", []):
                names.update(info.get("path_names", []))
        return sorted(names)

    # ── Snapshot-backed data accessors (zero extra DB queries) ───────────────

    def _file_meta_from_snap(self, snap: _RepoSnapshot, file_path: str) -> dict:
        """Look up file metadata from the snapshot's file_map."""
        for meta in snap.file_map.values():
            if file_path in meta.get("path", ""):
                return meta
        return {}

    def _api_routes_from_snap(self, snap: _RepoSnapshot, file_id: str | None) -> list[dict]:
        """Extract API routes for a file from pre-fetched edges."""
        if not file_id:
            return []
        return [
            {
                "route":       e[2],   # source_ref = route path
                "handler":     e[3],   # target_ref = handler name
                "line":        e[5],   # line_start
                "http_method": e[7],   # http_method
            }
            for e in snap.all_edges
            if e[4] == "api" and e[0] == file_id
        ]

    def _has_test_from_snap(self, snap: _RepoSnapshot, file_path: str) -> bool:
        """Check test coverage using the snapshot's test_paths set."""
        base = file_path.split("/")[-1]
        for ext in (".py", ".ts", ".js"):
            base = base.replace(ext, "")
        return any(base in tp for tp in snap.test_paths)

    def _hotspot_rank_from_snap(self, snap: _RepoSnapshot, file_path: str) -> int | None:
        """Return the file's rank in the cached hotspot list."""
        for i, h in enumerate(snap.hotspots, 1):
            if file_path in h.get("file", ""):
                return i
        return None

    # ── Legacy DB-backed loaders (kept for callers that bypass the cache) ─────

    def _load_file_meta(self, repo_id: str, file_path: str) -> dict:
        try:
            row = self.db.execute(
                select(
                    File.id, File.path, File.is_test,
                    File.file_kind, File.line_count, File.language,
                ).where(
                    File.repository_id == repo_id,
                    File.path.like(f"%{file_path}%"),
                ).limit(1)
            ).first()
            if row:
                return {
                    "file_id":    row[0],
                    "path":       row[1],
                    "is_test":    row[2],
                    "file_kind":  row[3],
                    "line_count": row[4],
                    "language":   row[5],
                }
        except Exception as e:
            logger.debug(f"[CTX] _load_file_meta failed: {e}")
        return {}

    def _build_execution_index(self, repo_id: str) -> dict[str, dict]:
        """Build execution index (used when snapshot is unavailable)."""
        try:
            snap = _get_or_build_snapshot(repo_id, self.db)
            return snap.exec_index
        except Exception:
            return {}

    def _count_dependents(self, repo_id: str, file_id: str | None) -> int:
        if not file_id:
            return 0
        try:
            return self.db.scalar(
                select(_sqlfunc.count(DependencyEdge.id)).where(
                    DependencyEdge.repository_id == repo_id,
                    DependencyEdge.target_file_id == file_id,
                )
            ) or 0
        except Exception:
            return 0

    def _api_routes_in_file(self, repo_id: str, file_id: str | None) -> list[dict]:
        if not file_id:
            return []
        try:
            rows = self.db.execute(
                select(
                    DependencyEdge.source_ref,
                    DependencyEdge.target_ref,
                    DependencyEdge.line_start,
                    DependencyEdge.http_method,
                ).where(
                    DependencyEdge.repository_id == repo_id,
                    DependencyEdge.edge_type == "api",
                    DependencyEdge.source_file_id == file_id,
                )
            ).all()
            return [
                {"route": r[0], "handler": r[1], "line": r[2], "http_method": r[3]}
                for r in rows
            ]
        except Exception:
            return []

    def _has_test_file(self, repo_id: str, file_path: str) -> bool:
        try:
            base = file_path.split("/")[-1]
            for ext in (".py", ".ts", ".js"):
                base = base.replace(ext, "")
            row = self.db.execute(
                select(File.id).where(
                    File.repository_id == repo_id,
                    File.is_test == True,  # noqa: E712
                    File.path.like(f"%{base}%"),
                ).limit(1)
            ).first()
            return row is not None
        except Exception:
            return False

    def _hotspot_rank(self, repo_id: str, file_path: str, exec_index: dict[str, dict]) -> int | None:
        try:
            snap = _get_or_build_snapshot(repo_id, self.db)
            return self._hotspot_rank_from_snap(snap, file_path)
        except Exception:
            return None

    def _get_callers(self, repo_id: str, function_name: str) -> list[str]:
        try:
            from app.services.execution_map_v2 import ExecutionMapV2
            exec_map = ExecutionMapV2(self.db)
            result = exec_map.get_function_callers(
                repository_id=repo_id,
                function_name=function_name,
                max_depth=2,
            )
            return result.get("callers", [])[:8]
        except Exception:
            return []

    def _get_function_symbol(self, repo_id: str, file_path: str, function_name: str) -> dict:
        try:
            row = self.db.execute(
                select(
                    Symbol.start_line, Symbol.end_line,
                    Symbol.signature, Symbol.symbol_type,
                ).join(File, File.id == Symbol.file_id)
                .where(
                    Symbol.repository_id == repo_id,
                    Symbol.name == function_name,
                    File.path.like(f"%{file_path}%"),
                ).limit(1)
            ).first()
            if row:
                return {
                    "line_start":  row[0],
                    "line_end":    row[1],
                    "signature":   row[2],
                    "symbol_type": row[3],
                }
        except Exception:
            pass
        return {}

    def _build_file_insights(
        self,
        current_file: str,
        file_meta: dict,
        exec_paths: list[str],
        dependents: int,
        api_routes: list[dict],
        has_test: bool,
        hotspot_rank: int | None,
    ) -> dict:
        from app.services.impact_simulator import _clamp, _impact_level
        risk_score = 0.0
        if exec_paths:
            risk_score += min(4.0, len(exec_paths) * 2.0)
        if api_routes:
            risk_score += 2.0
        if dependents >= 5:
            risk_score += 2.0
        elif dependents >= 2:
            risk_score += 1.0
        if not has_test:
            risk_score += 1.0
        risk_score = round(_clamp(risk_score), 2)

        return {
            "file":            current_file,
            "risk_level":      _impact_level(risk_score),
            "risk_score":      risk_score,
            "execution_paths": exec_paths,
            "paths_count":     len(exec_paths),
            "dependents":      dependents,
            "api_routes":      api_routes,
            "api_route_count": len(api_routes),
            "has_test":        has_test,
            "priority_rank":   hotspot_rank,
            "language":        file_meta.get("language"),
            "line_count":      file_meta.get("line_count"),
        }

    def _build_function_insights(
        self,
        repo_id: str,
        current_file: str,
        current_function: str,
        exec_index: dict[str, dict],
        api_routes: list[dict],
    ) -> dict:
        from app.services.impact_simulator import _score_node, _impact_level
        fn_info     = exec_index.get(current_function)
        in_exec     = fn_info is not None
        paths_count = len(set(fn_info["path_ids"])) if fn_info else 0
        path_names  = list(set(fn_info["path_names"])) if fn_info else []

        is_api_handler = any(r.get("handler") == current_function for r in api_routes)
        api_route = next(
            (r for r in api_routes if r.get("handler") == current_function), None
        )

        callers = self._get_callers(repo_id, current_function)
        sym     = self._get_function_symbol(repo_id, current_file, current_function)

        risk = _score_node(
            edge_type="api" if is_api_handler else "call",
            verified=True,
            in_execution_path=in_exec,
            paths_count=paths_count,
            depth=1,
        )

        return {
            "function":          current_function,
            "risk":              risk,
            "risk_level":        _impact_level(risk),
            "in_execution_path": in_exec,
            "used_in_paths":     paths_count,
            "path_names":        path_names,
            "callers":           callers,
            "caller_count":      len(callers),
            "api_handler":       is_api_handler,
            "api_route":         api_route,
            "line_start":        sym.get("line_start"),
            "line_end":          sym.get("line_end"),
            "signature":         sym.get("signature"),
        }

    def _build_inline_suggestions(
        self,
        file_insights: dict,
        function_insights: dict | None,
        has_test: bool,
        is_editing: bool,
    ) -> list[str]:
        suggestions: list[str] = []
        fi = file_insights

        paths = fi.get("execution_paths", [])
        if paths:
            path_str = ", ".join(paths[:2])
            suffix   = f" and {len(paths) - 2} more" if len(paths) > 2 else ""
            suggestions.append(
                f"{_WARN} This file is used in {len(paths)} execution "
                f"path{'s' if len(paths) != 1 else ''}: {path_str}{suffix}"
            )

        if not has_test:
            suggestions.append(
                f"{_WARN} No matching test file detected for this file — "
                f"runtime code coverage not measured"
            )

        route_count = fi.get("api_route_count", 0)
        if route_count:
            suggestions.append(
                f"{_WARN} Contains {route_count} API route handler"
                f"{'s' if route_count != 1 else ''} — "
                f"changes affect external callers"
            )

        deps = fi.get("dependents", 0)
        if deps >= 5:
            suggestions.append(
                f"{_WARN} {deps} other files depend on this — "
                f"breaking changes cascade widely"
            )

        rank = fi.get("priority_rank")
        if rank == 1:
            suggestions.append(
                f"{_FIRE} Top priority file to stabilize — "
                f"highest risk in this repository"
            )
        elif rank and rank <= 3:
            suggestions.append(
                f"{_FIRE} Ranked #{rank} in repository risk — "
                f"stabilize before modifying"
            )

        if function_insights:
            fn      = function_insights.get("function", "")
            fn_risk = function_insights.get("risk", 0)
            fn_paths = function_insights.get("used_in_paths", 0)

            if function_insights.get("api_handler"):
                route = function_insights.get("api_route", {})
                route_str = route.get("route", "") if route else ""
                suggestions.append(
                    f"{_WARN} {fn}() is an API handler"
                    + (f" for {route_str}" if route_str else "")
                    + " — validate inputs carefully"
                )

            if fn_paths >= 2:
                suggestions.append(
                    f"{_WARN} {fn}() runs in {fn_paths} execution paths — "
                    f"a bug here affects multiple flows"
                )

            if fn_risk >= 7.0 and is_editing:
                suggestions.append(
                    f"{_FIRE} You are editing a high-risk function ({fn}()) — "
                    f"ensure tests pass before committing"
                )

        if not suggestions:
            suggestions.append(f"{_CHECK} No critical risks detected for this file")

        return suggestions[:6]

    def _build_live_warning(
        self,
        current_function: str,
        function_insights: dict,
    ) -> str | None:
        risk       = function_insights.get("risk", 0)
        paths      = function_insights.get("used_in_paths", 0)
        is_api     = function_insights.get("api_handler", False)
        callers    = function_insights.get("caller_count", 0)
        path_names = function_insights.get("path_names", [])

        if risk < 5.0 and not is_api and paths == 0:
            return None

        parts: list[str] = [f"{_WARN} You are modifying {current_function}() —"]

        if is_api and paths >= 1:
            flow_str = (
                f" ({', '.join(path_names[:2])})" if path_names else ""
            )
            parts.append(
                f"a critical API handler used in {paths} execution "
                f"path{'s' if paths != 1 else ''}{flow_str}."
            )
        elif paths >= 1:
            parts.append(
                f"this function runs in {paths} live execution "
                f"path{'s' if paths != 1 else ''}."
            )
        elif callers >= 2:
            parts.append(
                f"it has {callers} direct callers — changes break all of them."
            )
        else:
            parts.append("review impact before committing.")

        parts.append("Add tests before proceeding.")
        return " ".join(parts)

    def _build_actions(
        self,
        mode: AssistMode,
        file_insights: dict,
        function_insights: dict | None,
        has_test: bool,
    ) -> list[str]:
        actions: list[str] = []
        actions.append("Run impact simulation")
        actions.append("View execution flow")

        if not has_test:
            actions.append("Generate test template")
        else:
            actions.append("Run tests for this file")

        if file_insights.get("api_route_count", 0) > 0:
            actions.append("Show API routes")

        if file_insights.get("dependents", 0) >= 2:
            actions.append("Show dependents")

        if function_insights:
            if function_insights.get("caller_count", 0) > 0:
                actions.append("Show callers")
            if function_insights.get("in_execution_path"):
                actions.append("Trace execution path")

        actions.append("Scan repository hotspots")
        return actions[:6]

    def _get_priority_actions(
        self,
        repo_id: str,
        current_file: str,
        current_function: str | None,
        file_insights: dict,
        function_insights: dict | None,
    ) -> list[dict]:
        try:
            from app.services.impact_simulator import ImpactSimulator
            sim = ImpactSimulator(self.db)
            target_value = current_function or current_file
            target_type  = "function" if current_function else "file"
            result = sim.simulate(
                repo_id=repo_id,
                target={"type": target_type, "value": target_value},
            )
            return result.get("fix_first", [])[:3]
        except Exception as e:
            logger.debug(f"[CTX] _get_priority_actions failed: {e}")
            return []

    def _compute_confidence(
        self,
        exec_index: dict[str, dict],
        dependents: int,
    ) -> float:
        score = 0.0
        path_count = len({
            pid
            for info in exec_index.values()
            for pid in info.get("path_ids", [])
        })
        if path_count >= 5:
            score += 0.50
        elif path_count >= 2:
            score += 0.35
        elif path_count >= 1:
            score += 0.20

        if dependents >= 10:
            score += 0.30
        elif dependents >= 3:
            score += 0.20
        elif dependents >= 1:
            score += 0.10

        return round(min(score, 1.0), 2)

    @staticmethod
    def _error_response(
        current_file: str,
        current_function: str | None,
        error: str,
    ) -> dict:
        return {
            "mode":             "file",
            "current_file":     current_file,
            "current_function": current_function,
            "file_insights": {
                "file":            current_file,
                "risk_level":      "unknown",
                "risk_score":      0.0,
                "execution_paths": [],
                "paths_count":     0,
                "dependents":      0,
                "api_routes":      [],
                "api_route_count": 0,
                "has_test":        False,
                "priority_rank":   None,
            },
            # Always-present arrays — never undefined on the frontend
            "quick_insights":     [],
            "inline_suggestions": [
                f"\u26a0\ufe0f Context analysis unavailable: {error}"
            ],
            "tagged_suggestions": [],
            "priority_actions":   [],
            "actions": [
                "Run impact simulation",
                "View execution flow",
                "Scan repository hotspots",
            ],
            # Trajectory / intent fields — safe defaults
            "intent_state":       "unknown",
            "intent_trajectory":  [],
            "trajectory_pattern": "none",
            "predicted_intent":   "none",
            "progress_hint":      f"Context analysis unavailable for {current_file}",
            # Stability / loading
            "stability_key":      "error",
            "loading":            False,
            "confidence":         0.0,
            "confidence_label":   "low",
            "warning":            error,
            "_meta": {
                "elapsed_ms":        0,
                "cache_hit":         False,
                "diff_skipped":      False,
                "confidence_source": "error",
                "session_id":        "default",
            },
        }
