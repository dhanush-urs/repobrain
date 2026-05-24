from collections import Counter
from pathlib import Path
from app.utils.file_utils import iter_repo_files

EXTENSION_LANGUAGE_MAP = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
    ".go": "Go", ".rs": "Rust", ".c": "C", ".h": "C",
    ".cpp": "C++", ".hpp": "C++", ".cc": "C++", ".cxx": "C++",
    ".cs": "C#", ".rb": "Ruby", ".php": "PHP", ".swift": "Swift",
    ".kt": "Kotlin", ".kts": "Kotlin", ".scala": "Scala",
    ".sh": "Shell", ".sql": "SQL", ".html": "HTML", ".htm": "HTML",
    ".css": "CSS", ".scss": "CSS", ".sass": "CSS", ".xml": "XML",
    ".svg": "SVG",
}

def detect_file_language(path: Path) -> str | None:
    if path.name == "Dockerfile": return "Dockerfile"
    return EXTENSION_LANGUAGE_MAP.get(path.suffix.lower())

def detect_languages(repo_root: Path) -> dict:
    counter = Counter()
    weighted_scores = Counter()

    for path in iter_repo_files(repo_root):
        if not path.is_file(): continue
        
        language = detect_file_language(path)
        if language:
            counter[language] += 1
            
            # Base weight for volume
            weight = 1.0
            
            # Entrypoint weight
            if path.name in {"main.py", "app.py", "index.js", "index.ts", "main.go", "main.rs"}:
                weight += 50.0
            
            # Lower priority paths
            path_str = str(path.relative_to(repo_root)).lower()
            if any(x in path_str for x in {"/docs/", "/tests/", "/examples/", "/fixtures/", "/generated/"}):
                weight *= 0.1
                
            weighted_scores[language] += weight

    total = sum(counter.values())
    primary_language = None
    if weighted_scores:
        primary_language = weighted_scores.most_common(1)[0][0]

    # Suppress incidental languages: must be at least 2% of weighted score to be included
    total_score = sum(weighted_scores.values())
    filtered_counts = {}
    for lang, count in counter.items():
        score = weighted_scores.get(lang, 0)
        if total_score > 0 and (score / total_score) > 0.02:
            filtered_counts[lang] = count
        elif total < 100:
            # If repo is very small, keep everything
            filtered_counts[lang] = count

    return {
        "primary_language": primary_language,
        "language_counts": filtered_counts,
        "total_detected_code_files": total,
    }
