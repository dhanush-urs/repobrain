import json
import logging
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.llm.providers import get_chat_provider

logger = logging.getLogger(__name__)

class SymbolIntelligenceService:
    def __init__(self, db: Session):
        self.db = db

    def get_symbol_intelligence(self, repo_id: str, symbol_name: str) -> dict:
        """
        Fetch symbol from DB, get its file content, and use LLM to generate structured intelligence.
        """
        # Find the symbol in the repo
        # Take the first matching symbol (assuming name is mostly unique or we just want any definition)
        symbol = self.db.scalar(
            select(Symbol).where(
                Symbol.repository_id == repo_id,
                Symbol.name == symbol_name
            ).limit(1)
        )

        if not symbol:
            raise HTTPException(status_code=404, detail=f"Symbol '{symbol_name}' not found in repository.")

        # Get file content
        file_record = self.db.scalar(select(File).where(File.id == symbol.file_id))
        if not file_record or not file_record.content:
            raise HTTPException(status_code=404, detail="File content not found for symbol.")

        file_content = file_record.content
        lines = file_content.split("\n")
        
        # Extract snippet with some padding
        start = max(0, symbol.start_line - 5)
        end = min(len(lines), symbol.end_line + 20)
        snippet = "\n".join(lines[start:end])

        provider = get_chat_provider()
        if not provider:
            raise HTTPException(status_code=503, detail="LLM provider not configured.")

        system_prompt = (
            "You are a strict code analysis assistant. Analyze the provided symbol snippet and return a raw JSON object "
            "with structured intelligence.\n"
            "Return ONLY raw JSON, without markdown formatting or code blocks.\n\n"
            "Rules based on symbol type:\n"
            "- If it is a Function: return { \"type\": \"function\", \"purpose\": \"...\", \"parameters\": [\"...\"], "
            "\"return_types\": [\"...\"], \"called_by\": [\"...\"], \"calls\": [\"...\"], \"dependencies\": [\"...\"], "
            "\"related_apis\": [\"...\"], \"related_tables\": [\"...\"] }\n"
            "- If it is a Class: return { \"type\": \"class\", \"methods\": [\"...\"], \"dependencies\": [\"...\"], "
            "\"responsibilities\": [\"...\"], \"relationships\": [\"...\"] }\n"
            "- If it is a Service: return { \"type\": \"service\", \"apis_using_service\": [\"...\"], "
            "\"tables_accessed\": [\"...\"], \"external_dependencies\": [\"...\"] }\n"
            "Infer as much as possible from the code. If a field cannot be inferred, return an empty array or 'Unknown'."
        )

        user_prompt = f"Symbol Name: {symbol.name}\nType: {symbol.symbol_type}\n\nCode Snippet:\n{snippet}"

        try:
            raw = provider.answer(system_prompt, user_prompt).strip()
            if raw.startswith("```"):
                raw = raw.split("```", 2)[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.rsplit("```", 1)[0]
            
            data = json.loads(raw)
            return {
                "symbol_name": symbol.name,
                "file_path": file_record.path,
                "intelligence": data
            }
        except Exception as e:
            logger.error(f"Failed to generate symbol intelligence: {e}")
            raise HTTPException(status_code=500, detail="Failed to generate symbol intelligence.")

    def get_file_intelligence(self, repo_id: str, file_path: str) -> dict:
        """
        Fetch file from DB, get its content, and use LLM to generate structured file intelligence.
        """
        file_record = self.db.scalar(
            select(File).where(
                File.repository_id == repo_id,
                File.path == file_path
            )
        )

        if not file_record or not file_record.content:
            raise HTTPException(status_code=404, detail=f"File '{file_path}' not found in repository.")

        provider = get_chat_provider()
        if not provider:
            raise HTTPException(status_code=503, detail="LLM provider not configured.")

        # Provide up to 500 lines to LLM
        content = "\n".join(file_record.content.split("\n")[:500])

        system_prompt = (
            "You are a strict code analysis assistant. Analyze the provided file content and return a raw JSON object "
            "with structured intelligence.\n"
            "Return ONLY raw JSON, without markdown formatting or code blocks.\n\n"
            "Format:\n"
            "{ \"type\": \"file\", \"purpose\": \"...\", \"main_exports\": [\"...\"], "
            "\"dependencies\": [\"...\"], \"related_files\": [\"...\"] }\n"
            "Infer as much as possible from the code. If a field cannot be inferred, return an empty array or 'Unknown'."
        )

        user_prompt = f"File Path: {file_record.path}\n\nContent:\n{content}"

        try:
            raw = provider.answer(system_prompt, user_prompt).strip()
            if raw.startswith("```"):
                raw = raw.split("```", 2)[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.rsplit("```", 1)[0]
            
            data = json.loads(raw)
            return {
                "file_path": file_record.path,
                "intelligence": data
            }
        except Exception as e:
            logger.error(f"Failed to generate file intelligence: {e}")
            raise HTTPException(status_code=500, detail="Failed to generate file intelligence.")
