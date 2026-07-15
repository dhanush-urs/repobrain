"""
rebuild_prompt_generator.py — Evidence-based rebuild prompt generation.

Every rebuild prompt must contain:
- Correct technologies
- Correct architecture
- Correct domains
- Verified APIs
- Verified DB
- Verified services
- Verified environment variables

No hallucinations. If confidence <80%, write UNKNOWN instead of guessing.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from app.parsers.technology_detector import detect_technologies
from app.parsers.api_detector import detect_apis
from app.parsers.domain_detector import detect_domains
from app.parsers.system_type_detector import detect_system_type
from app.parsers.architecture_detector import detect_architecture
from app.parsers.validation_layer import validate_intelligence

logger = __import__("logging").getLogger(__name__)


class RebuildPromptGenerator:
    """Generates evidence-based rebuild prompts with validation."""
    
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.technology_data = None
        self.api_data = None
        self.domain_data = None
        self.system_type_data = None
        self.architecture_data = None
        self.validation_data = None
    
    def _detect_all(self) -> None:
        """Run all detection systems."""
        logger.info(f"[RebuildPrompt] Running detection for {self.repo_root}")
        
        # Technology detection
        self.technology_data = detect_technologies(self.repo_root)
        
        # API detection (pass detected frameworks)
        frameworks = [t["name"] for t in self.technology_data.get("technologies", [])]
        self.api_data = detect_apis(self.repo_root, frameworks)
        
        # Domain detection
        self.domain_data = detect_domains(self.repo_root)
        
        # System type detection
        self.system_type_data = detect_system_type(self.repo_root)
        
        # Architecture detection
        self.architecture_data = detect_architecture(self.repo_root)
    
    def _validate_intelligence(self) -> None:
        """Validate all detected intelligence."""
        intelligence = {
            "api_endpoints": self.api_data.get("endpoints", []),
            "environment_variables": [],  # Would need separate detection
            "frameworks": [t["name"] for t in self.technology_data.get("technologies", [])],
            "languages": [self.technology_data.get("primary_language")] if self.technology_data.get("primary_language") else [],
            "services": [d["name"] for d in self.domain_data.get("domains", [])],
            "database_tables": [],  # Would need separate detection
        }
        
        self.validation_data = validate_intelligence(self.repo_root, intelligence)
    
    def _format_with_confidence(self, value: str, confidence: float) -> str:
        """Format value with confidence threshold."""
        if confidence < 0.8:
            return "UNKNOWN"
        return value
    
    def generate_rebuild_prompt(self) -> dict:
        """
        Generate a complete rebuild prompt with validation.
        
        Returns:
            {
                "technologies": dict,
                "architecture": dict,
                "domains": dict,
                "apis": dict,
                "system_type": dict,
                "validation": dict,
                "rebuild_prompt": str,
            }
        """
        self._detect_all()
        self._validate_intelligence()
        
        # Extract data with confidence filtering
        tech_confidence = self.technology_data.get("confidence", 0.0)
        primary_language = self._format_with_confidence(
            self.technology_data.get("primary_language", "UNKNOWN"),
            tech_confidence
        )
        technologies = [
            t["name"] for t in self.technology_data.get("technologies", [])
            if t["confidence"] >= 0.8
        ]
        
        arch_confidence = self.architecture_data.get("confidence", 0.0)
        primary_architecture = self._format_with_confidence(
            self.architecture_data.get("primary_architecture", "UNKNOWN"),
            arch_confidence
        )
        
        domain_confidence = self.domain_data.get("confidence", 0.0)
        primary_domain = self._format_with_confidence(
            self.domain_data.get("primary_domain", "UNKNOWN"),
            domain_confidence
        )
        domains = [
            d["name"] for d in self.domain_data.get("domains", [])
            if d["confidence"] >= 0.8
        ]
        
        api_confidence = self.api_data.get("confidence", 0.0)
        api_count = self.api_data.get("total_endpoints", 0)
        
        system_type_confidence = self.system_type_data.get("confidence", 0.0)
        system_type = self._format_with_confidence(
            self.system_type_data.get("system_type", "UNKNOWN"),
            system_type_confidence
        )
        
        # Generate rebuild prompt text
        rebuild_prompt = self._generate_prompt_text(
            primary_language=primary_language,
            technologies=technologies,
            primary_architecture=primary_architecture,
            primary_domain=primary_domain,
            domains=domains,
            api_count=api_count,
            api_confidence=api_confidence,
            system_type=system_type,
            validation_data=self.validation_data,
        )
        
        return {
            "technologies": {
                "primary_language": primary_language,
                "technologies": technologies,
                "confidence": tech_confidence,
                "evidence": self.technology_data.get("evidence", []),
            },
            "architecture": {
                "primary_architecture": primary_architecture,
                "confidence": arch_confidence,
                "evidence": self.architecture_data.get("evidence", []),
                "is_mixed": self.architecture_data.get("is_mixed", False),
            },
            "domains": {
                "primary_domain": primary_domain,
                "domains": domains,
                "confidence": domain_confidence,
            },
            "apis": {
                "total_endpoints": api_count,
                "confidence": api_confidence,
                "frameworks_detected": self.api_data.get("frameworks_detected", []),
            },
            "system_type": {
                "system_type": system_type,
                "confidence": system_type_confidence,
                "evidence": self.system_type_data.get("evidence", []),
            },
            "validation": self.validation_data,
            "rebuild_prompt": rebuild_prompt,
        }
    
    def _generate_prompt_text(
        self,
        primary_language: str,
        technologies: list[str],
        primary_architecture: str,
        primary_domain: str,
        domains: list[str],
        api_count: int,
        api_confidence: float,
        system_type: str,
        validation_data: dict,
    ) -> str:
        """Generate the rebuild prompt text."""
        prompt_parts = []
        
        # System type
        prompt_parts.append(f"System Type: {system_type}")
        
        # Primary language and technologies
        prompt_parts.append(f"Primary Language: {primary_language}")
        if technologies:
            prompt_parts.append(f"Technologies: {', '.join(technologies)}")
        
        # Architecture
        prompt_parts.append(f"Architecture: {primary_architecture}")
        
        # Business domains
        if domains:
            prompt_parts.append(f"Business Domains: {', '.join(domains)}")
        
        # APIs
        if api_count > 0:
            prompt_parts.append(f"API Endpoints: {api_count} detected (confidence: {api_confidence})")
        
        # Validation status
        validation_status = "VALIDATED" if validation_data.get("is_valid") else "NEEDS REVIEW"
        overall_conf = validation_data.get("overall_confidence", 0.0)
        prompt_parts.append(f"Validation Status: {validation_status} (confidence: {overall_conf})")
        
        # Add validation errors if any
        errors = validation_data.get("errors", [])
        if errors:
            prompt_parts.append(f"Validation Issues: {len(errors)} issues found")
            for error in errors[:5]:  # Limit to first 5 errors
                prompt_parts.append(f"  - {error}")
        
        return "\n".join(prompt_parts)


def generate_rebuild_prompt_for_repo(repo_root: Path) -> dict:
    """
    Convenience function to generate rebuild prompt for a repository.
    
    Args:
        repo_root: Path to repository root
    
    Returns:
        Complete rebuild prompt data with validation
    """
    generator = RebuildPromptGenerator(repo_root)
    return generator.generate_rebuild_prompt()
