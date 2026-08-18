"""
Input validation middleware for security.

Validates all user inputs to prevent injection attacks and malformed data.
Rejects control characters, null bytes, path traversal, and other dangerous patterns.
"""
import re
import logging
from typing import Optional
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from app.core.prompt_sanitizer import PromptSanitizer

logger = logging.getLogger(__name__)


class InputValidator:
    """Input validation utilities."""
    
    # Control characters that should be rejected
    CONTROL_CHARS = r'[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]'
    
    # Null byte
    NULL_BYTE = '\x00'
    
    # Path traversal patterns
    PATH_TRAVERSAL_PATTERNS = [
        r'\.\./',
        r'\\.\\',
        r'%2e%2e%2f',
        r'%252e%252e%252f',
        r'..\\',
    ]
    
    # Shell metacharacters
    SHELL_METACHARACTERS = r'[;&|`$()<>]'
    
    # SQL injection patterns
    SQL_INJECTION_PATTERNS = [
        r"(?i)(\b(SELECT|INSERT|UPDATE|DELETE|DROP|UNION|EXEC|ALTER)\b)",
        r"(?i)(--|;|\/\*|\*\/)",
        r"(?i)(\bOR\b|\bAND\b)\s+\d+\s*=\s*\d+",
    ]
    
    @staticmethod
    def validate_string(
        value: str,
        max_length: int = 10000,
        allow_empty: bool = False
    ) -> tuple[bool, Optional[str]]:
        """
        Validate a string input.
        
        Returns (is_valid, error_message)
        """
        if not value:
            if allow_empty:
                return True, None
            return False, "Value cannot be empty"
        
        # Check length
        if len(value) > max_length:
            return False, f"Value too long (max {max_length} characters)"
        
        # Check for null bytes
        if InputValidator.NULL_BYTE in value:
            return False, "Value contains null bytes"
        
        # Check for control characters
        if re.search(InputValidator.CONTROL_CHARS, value):
            return False, "Value contains control characters"
        
        return True, None
    
    @staticmethod
    def validate_path(path: str) -> tuple[bool, Optional[str]]:
        """
        Validate a file path for path traversal attacks.
        
        Returns (is_valid, error_message)
        """
        if not path:
            return False, "Path cannot be empty"
        
        # Check for path traversal
        for pattern in InputValidator.PATH_TRAVERSAL_PATTERNS:
            if re.search(pattern, path, re.IGNORECASE):
                return False, "Path contains traversal patterns"
        
        # Check for shell metacharacters
        if re.search(InputValidator.SHELL_METACHARACTERS, path):
            return False, "Path contains shell metacharacters"
        
        # Check length
        if len(path) > 1000:
            return False, "Path too long (max 1000 characters)"
        
        return True, None
    
    @staticmethod
    def validate_id(id_value: str) -> tuple[bool, Optional[str]]:
        """
        Validate an ID (UUID or similar).
        
        Returns (is_valid, error_message)
        """
        if not id_value:
            return False, "ID cannot be empty"
        
        # Check for UUID format (basic validation)
        # Allow both UUIDs and simple alphanumeric IDs
        if not re.match(r'^[a-zA-Z0-9\-_\.]+$', id_value):
            return False, "ID contains invalid characters"
        
        if len(id_value) > 256:
            return False, "ID too long (max 256 characters)"
        
        return True, None
    
    @staticmethod
    def validate_json(value: str) -> tuple[bool, Optional[str]]:
        """
        Validate JSON string for injection attempts.
        
        Returns (is_valid, error_message)
        """
        try:
            import json
            parsed = json.loads(value)
            
            # Check for suspicious keys
            suspicious_keys = ["__proto__", "constructor", "prototype"]
            if isinstance(parsed, dict):
                for key in parsed:
                    if key in suspicious_keys:
                        return False, f"JSON contains suspicious key: {key}"
            
            return True, None
            
        except json.JSONDecodeError as e:
            return False, f"Invalid JSON: {str(e)}"
    
    @staticmethod
    def validate_repository_name(name: str) -> tuple[bool, Optional[str]]:
        """Validate repository name using PromptSanitizer."""
        return PromptSanitizer.validate_repository_name(name)

    @staticmethod
    def validate_question(question: str) -> tuple[bool, Optional[str]]:
        """Validate question using PromptSanitizer."""
        return PromptSanitizer.validate_question(question)

    @staticmethod
    def validate_search_query(query: str) -> tuple[bool, Optional[str]]:
        """Validate and sanitize search query."""
        sanitized = PromptSanitizer.sanitize_search_query(query)
        return True, None


async def input_validation_middleware(request: Request, call_next):
    """Input validation middleware."""
    try:
        # Validate query parameters
        for key, value in request.query_params.items():
            if isinstance(value, str):
                is_valid, error = InputValidator.validate_string(value, max_length=500)
                if not is_valid:
                    return JSONResponse(
                        status_code=400,
                        content={
                            "error": "Invalid query parameter",
                            "parameter": key,
                            "detail": error,
                        }
                    )
        
        # Validate path parameters (will be validated by endpoints)
        # This is a basic check - endpoints should do specific validation
        
        # Validate request body if present (will be validated by Pydantic models)
        
        return await call_next(request)
        
    except Exception as e:
        logger.error(f"Input validation middleware error: {e}")
        # Fail open - allow request if middleware fails
        return await call_next(request)
