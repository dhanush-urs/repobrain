import os
import re

file_path = "apps/api/app/services/overview_insights_service.py"
with open(file_path, "r") as f:
    content = f.read()

# Replace the payload dict to include new keys
old_payload = """        payload = {
            "totalFiles": total_files,
            "primaryFramework": primary_framework,
            "architectureMode": architecture_mode,
            "analysisConfidence": analysis_confidence,
            "languages": languages,
            "stack": stack,
        }"""

# Map status to analysisState
state_mapping = """        raw_status = repo_row.status if repo_row else "unknown"
        
        # Determine strict enum analysisState
        analysis_state = "QUEUED"
        if raw_status in {"pending", "queued"}:
            analysis_state = "QUEUED"
        elif raw_status == "cloning":
            analysis_state = "CLONING"
        elif raw_status in {"scanning", "indexing"}:
            analysis_state = "SCANNING"
        elif raw_status in {"parsing", "embedding", "running"}:
            analysis_state = "ANALYZING"
        elif raw_status in {"embedded", "finalizing"}:
            analysis_state = "FINALIZING"
        elif raw_status == "ready":
            analysis_state = "READY"
        elif raw_status in {"failed", "error"}:
            analysis_state = "ERROR"
            
        analysis_complete = analysis_state == "READY"
        
        # Completeness
        intelligence_completeness = "PARTIAL INDEX"
        if analysis_complete:
            intelligence_completeness = "FULL INDEX"
            
        payload = {
            "totalFiles": total_files,
            "primaryFramework": primary_framework,
            "architectureMode": architecture_mode,
            "analysisConfidence": analysis_confidence,
            "languages": languages,
            "stack": stack,
            "analysisState": analysis_state,
            "analysisComplete": analysis_complete,
            "analysisCompletedAt": repo_row.updated_at.isoformat() if (repo_row and repo_row.updated_at and analysis_complete) else None,
            "repoMode": architecture_mode.upper(),
            "intelligenceCompleteness": intelligence_completeness
        }"""

new_content = content.replace(old_payload, state_mapping)

with open(file_path, "w") as f:
    f.write(new_content)

print("Done")
