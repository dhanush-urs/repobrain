import re
from typing import Tuple, List, Dict, Any

class ContextResolver:
    """Resolves conversational context for Ask Repo."""

    @staticmethod
    def resolve_query(question: str, history: List[Dict[str, Any]] | None, repository_id: str = "") -> Tuple[str, bool, List[Any]]:
        """
        Resolves pronouns and context from history.
        Returns: (resolved_question, is_follow_up, previous_evidence)
        """
        if not history:
            return question, False, []

        q_lower = question.lower()
        pronoun_words = {"it", "this", "that", "they", "those", "them"}
        pronoun_phrases = ["the above", "the previous", "same", "there", "the project", "the repository"]
        
        words = set(re.findall(r'\b\w+\b', q_lower))
        has_pronoun = any(p in words for p in pronoun_words) or any(p in q_lower for p in pronoun_phrases)
        
        is_follow_up = False
        resolved_question = question
        previous_evidence = []
        
        if len(history) >= 2:
            last_asst_msg = history[-1]
            if last_asst_msg.get("role") == "assistant":
                # Convert the evidence items into dicts if they aren't already
                raw_evidence = last_asst_msg.get("evidence") or []
                previous_evidence = []
                for ev in raw_evidence:
                    if isinstance(ev, dict):
                        previous_evidence.append(ev)
                    elif hasattr(ev, 'dict'):
                        previous_evidence.append(ev.dict())
                    elif hasattr(ev, 'model_dump'):
                        previous_evidence.append(ev.model_dump())
                        
            if has_pronoun:
                is_follow_up = True
                
                # Deterministic rewrites based on previous evidence or query
                previous_subjects = []
                if len(history) >= 2:
                    last_user_msg = history[-2]
                    last_q = last_user_msg.get("content", "")
                    
                    # Look at previous evidence for explicit symbols/files
                    for ev in previous_evidence:
                        if ev.get("match_type") in ("symbol", "class", "function", "method"):
                            name = ev.get("snippet", "").split()[1] if ev.get("snippet") else ev.get("file_path")
                            previous_subjects.append(name)
                        elif ev.get("chunk_id") and ":" in ev.get("chunk_id"):
                            previous_subjects.append(ev.get("chunk_id").split(":")[0].split("/")[-1])
                            
                # Fallback to last question's nouns if no evidence?
                replacement = "the repository"
                if previous_subjects:
                    replacement = previous_subjects[0]
                    if len(previous_subjects) > 1:
                        replacement = " or ".join(list(set(previous_subjects[:3])))
                
                # Replace pronouns
                resolved_question = re.sub(r'\b(it|that)\b', replacement, question, flags=re.IGNORECASE)
                resolved_question = re.sub(r'\b(this)\b', 'this repository', resolved_question, flags=re.IGNORECASE)
                
            # Another heuristic: short questions with no nouns might be follow-ups.
            elif len(words) <= 5:
                is_follow_up = True

        return resolved_question, is_follow_up, previous_evidence
