"""
Blueprint Validator Service

Validates that a blueprint conforms to evidence-backed standards:
- All claims have provenance
- Confidence thresholds are met
- No UNKNOWN evidence in critical sections
- Cross-consistency between sections
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from collections import Counter

from app.schemas.blueprint import (
    BlueprintFullResponse,
    BlueprintValidationResult,
    BlueprintValidationIssue,
    BlueprintValidationConfig,
    EvidenceStatus,
    BlueprintTechnologyItem,
    BlueprintAPIEndpoint,
    BlueprintDomainItem,
    BlueprintServiceItem,
    BlueprintWorkflowItem,
    BlueprintSecurityItem,
    BlueprintEnvironmentVariable,
    BlueprintRepositoryRisk,
    BlueprintGapItem,
)

logger = logging.getLogger(__name__)


class BlueprintValidator:
    """
    Validates a blueprint against evidence-backed standards.

    The validator ensures:
    1. All factual claims have provenance (EvidenceRef)
    2. Minimum confidence thresholds are met per section
    3. Critical sections don't contain UNKNOWN evidence
    4. Cross-consistency between sections (e.g., tech stack matches APIs)
    """

    def __init__(self, config: Optional[BlueprintValidationConfig] = None):
        self.config = config or BlueprintValidationConfig()

    def validate(self, blueprint: BlueprintFullResponse) -> BlueprintValidationResult:
        """
        Validate a complete blueprint.

        Returns BlueprintValidationResult with issues, score, and summary.
        """
        issues: List[BlueprintValidationIssue] = []
        warnings: List[str] = []

        # 1. Validate provenance coverage per section
        self._validate_provenance_coverage(blueprint, issues)

        # 2. Validate confidence thresholds
        self._validate_confidence_thresholds(blueprint, issues)

        # 3. Reject UNKNOWN in critical sections
        self._reject_unknown_in_critical(blueprint, issues)

        # 4. Cross-consistency checks
        self._validate_cross_consistency(blueprint, issues, warnings)

        # 5. Validate evidence quality
        self._validate_evidence_quality(blueprint, issues)

        # 6. NEW: Validate testing framework separation
        self._validate_testing_framework_separation(blueprint, issues)

        # 7. NEW: Validate evidence tiers for application frameworks
        self._validate_evidence_tiers(blueprint, issues)

        # 8. Backward-compat section validation
        self._validate_backward_compat(blueprint, issues)

        # Compute overall score
        score = self._compute_score(blueprint, issues)

        is_valid = score >= self.config.min_overall_confidence and not any(
            i.severity == "error" for i in issues
        )

        summary = self._build_summary(blueprint, issues)

        return BlueprintValidationResult(
            is_valid=is_valid,
            overall_score=score,
            issues=issues,
            warnings=warnings,
            summary=summary,
        )

    def _validate_provenance_coverage(
        self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]
    ) -> None:
        """Ensure all claims in required sections have provenance."""

        sections_to_check = self.config.require_provenance_for

        for section_name in sections_to_check:
            section_data = self._get_section(blueprint, section_name)
            if not section_data:
                continue

            if isinstance(section_data, list):
                for idx, item in enumerate(section_data):
                    self._check_item_provenance(section_name, idx, item, issues)
            elif hasattr(section_data, '__dict__'):
                # Check list attributes of the object
                for attr_name in dir(section_data):
                    if attr_name.startswith('_'):
                        continue
                    attr_value = getattr(section_data, attr_name, None)
                    if isinstance(attr_value, list) and attr_value:
                        for idx, item in enumerate(attr_value):
                            self._check_item_provenance(f"{section_name}.{attr_name}", idx, item, issues)
                # Also check the object itself
                self._check_item_provenance(section_name, 0, section_data, issues)

    def _check_item_provenance(
        self, section: str, index: int, item: Any, issues: List[BlueprintValidationIssue]
    ) -> None:
        """Check if an item has valid provenance."""
        if not hasattr(item, 'evidence'):
            return

        evidence = getattr(item, 'evidence', None)
        if not evidence or len(evidence) == 0:
            status = getattr(item, 'status', None)
            issues.append(BlueprintValidationIssue(
                section=section,
                field=f"[{index}]",
                issue_type="missing_provenance",
                severity="warning",
                message=f"Item has no provenance evidence",
                expected_status=EvidenceStatus.VERIFIED,
                actual_status=status if isinstance(status, EvidenceStatus) else EvidenceStatus.UNKNOWN,
            ))

    def _validate_confidence_thresholds(
        self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]
    ) -> None:
        """Validate minimum confidence thresholds."""

        # Check overall confidence
        if blueprint.confidence_report.overall < self.config.min_overall_confidence:
            issues.append(BlueprintValidationIssue(
                section="confidence_report",
                field="overall",
                issue_type="low_confidence",
                severity="error" if blueprint.confidence_report.overall < 30 else "warning",
                message=f"Overall confidence {blueprint.confidence_report.overall}% below minimum {self.config.min_overall_confidence}%",
                expected_status=None,
                actual_status=EvidenceStatus.WEAK,
            ))

        # Check per-section confidence
        section_confidences = {
            "repository_type": blueprint.confidence_report.repository_type,
            "architecture": blueprint.confidence_report.architecture,
            "tech_stack": blueprint.confidence_report.tech_stack,
            "services": blueprint.confidence_report.services,
            "workflows": blueprint.confidence_report.workflows,
            "database": blueprint.confidence_report.database,
            "api": blueprint.confidence_report.api,
            "domains": blueprint.confidence_report.domains,
        }

        for section, conf in section_confidences.items():
            if conf < 30:  # Hard floor
                issues.append(BlueprintValidationIssue(
                    section="confidence_report",
                    field=section,
                    issue_type="low_confidence",
                    severity="warning",
                    message=f"{section} confidence {conf}% below 30% floor",
                    actual_status=EvidenceStatus.WEAK,
                ))

    def _reject_unknown_in_critical(
        self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]
    ) -> None:
        """Reject UNKNOWN evidence status in critical sections."""

        critical_sections = self.config.reject_unknown_in

        for section_path in critical_sections:
            items = self._get_nested_section(blueprint, section_path)
            if not items:
                continue

            if isinstance(items, list):
                for idx, item in enumerate(items):
                    self._check_unknown_rejection(section_path, idx, item, issues)
            else:
                self._check_unknown_rejection(section_path, 0, items, issues)

    def _check_unknown_rejection(
        self, section: str, index: int, item: Any, issues: List[BlueprintValidationIssue]
    ) -> None:
        """Check if item has UNKNOWN status in critical section."""
        status = getattr(item, 'status', None)
        if isinstance(status, EvidenceStatus) and status == EvidenceStatus.UNKNOWN:
            issues.append(BlueprintValidationIssue(
                section=section,
                field=f"[{index}]",
                issue_type="unknown_rejected",
                severity="error",
                message=f"UNKNOWN evidence status rejected in critical section",
                expected_status=EvidenceStatus.VERIFIED,
                actual_status=EvidenceStatus.UNKNOWN,
            ))

    def _validate_cross_consistency(
        self,
        blueprint: BlueprintFullResponse,
        issues: List[BlueprintValidationIssue],
        warnings: List[str],
    ) -> None:
        """Cross-consistency validation between sections."""

        # Tech stack frameworks should match API frameworks
        tech_frameworks = {item.name.lower() for item in blueprint.technology_stack.frameworks}
        api_frameworks = {ep.framework.lower() for ep in blueprint.api_architecture if ep.framework}

        # If APIs claim FastAPI but tech stack doesn't list it
        for api_fw in api_frameworks:
            if api_fw and api_fw not in tech_frameworks and api_fw != "unknown":
                warnings.append(f"API framework '{api_fw}' not reflected in technology stack")

        # Database in tech stack should match database architecture
        tech_dbs = {item.name.lower() for item in blueprint.technology_stack.databases}
        if blueprint.database_architecture.db_type:
            db_type = blueprint.database_architecture.db_type.lower()
            if db_type and db_type not in tech_dbs and db_type != "unknown":
                warnings.append(f"Database '{db_type}' in architecture not in technology stack")

        # Domains should have at least some evidence
        for idx, domain in enumerate(blueprint.business_domains):
            if not domain.evidence and not domain.files and not domain.symbols:
                issues.append(BlueprintValidationIssue(
                    section="business_domains",
                    field=f"[{idx}].{domain.name}",
                    issue_type="inconsistent",
                    severity="warning",
                    message=f"Domain '{domain.name}' has no evidence, files, or symbols",
                ))

        # Services should have file evidence
        for idx, svc in enumerate(blueprint.service_architecture):
            if not svc.evidence and not svc.file:
                issues.append(BlueprintValidationIssue(
                    section="service_architecture",
                    field=f"[{idx}].{svc.name}",
                    issue_type="missing_provenance",
                    severity="warning",
                    message=f"Service '{svc.name}' has no file reference or evidence",
                ))

        # API endpoints must have handler evidence
        for idx, ep in enumerate(blueprint.api_architecture):
            if not ep.handler and not ep.handler_file:
                issues.append(BlueprintValidationIssue(
                    section="api_architecture",
                    field=f"[{idx}].{ep.method} {ep.path}",
                    issue_type="missing_provenance",
                    severity="warning",
                    message=f"API endpoint {ep.method} {ep.path} has no handler reference",
                ))

    def _validate_evidence_quality(
        self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]
    ) -> None:
        """Validate evidence quality - check for weak evidence patterns."""

        # Check evidence report consistency
        er = blueprint.evidence_report
        if er.total_claims > 0:
            validation_rate = er.validated_claims / er.total_claims
            if validation_rate < self.config.min_verifiable_coverage:
                issues.append(BlueprintValidationIssue(
                    section="evidence_report",
                    field="validation_rate",
                    issue_type="low_confidence",
                    severity="warning",
                    message=f"Only {validation_rate:.0%} claims validated (minimum {self.config.min_verifiable_coverage:.0%})",
                ))

        # Check critic notes for systemic issues
        for note in er.critic_notes:
            if "downgraded" in note.lower() or "rejected" in note.lower():
                warnings.append(f"Evidence critic: {note}")

    def _validate_testing_framework_separation(self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]) -> None:
        """Ensure testing frameworks are not classified as application frameworks."""
        testing_frameworks = {"pytest", "jest", "vitest", "mocha", "cypress", "playwright",
                             "junit", "testng", "xunit", "nunit", "mstest", "unittest",
                             "test", "testing", "spec", "specs"}
        
        # Check technology stack frameworks
        tech_stack = blueprint.technology_stack
        for fw in tech_stack.frameworks:
            fw_name = fw.name.lower()
            if fw_name in testing_frameworks:
                fc = fw.framework_category
                if fc and fc != "testing_framework":
                    issues.append(BlueprintValidationIssue(
                        section="technology_stack",
                        field=f"frameworks[{fw.name}]",
                        issue_type="inconsistent",
                        severity="error",
                        message=f"Testing framework '{fw.name}' should be classified as 'testing_framework', not '{fc}'",
                        expected_status=EvidenceStatus.UNKNOWN,
                        actual_status=fw.status,
                    ))
        
        # Check testing_frameworks section
        for tf in tech_stack.testing_frameworks:
            if tf.framework_category and tf.framework_category != "testing_framework":
                issues.append(BlueprintValidationIssue(
                    section="technology_stack",
                    field=f"testing_frameworks[{tf.name}]",
                    issue_type="inconsistent",
                    severity="error",
                    message=f"Testing framework '{tf.name}' has incorrect framework_category '{tf.framework_category}'",
                ))

    def _validate_evidence_tiers(self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]) -> None:
        """Validate that CONFIRMED frameworks have Tier 1 evidence."""
        # Application frameworks with CONFIRMED/VERIFIED status should have Tier 1 evidence
        for fw in blueprint.technology_stack.frameworks:
            if fw.framework_category == "application_framework":
                if fw.status in (EvidenceStatus.VERIFIED, "CONFIRMED"):
                    has_tier1 = any(e.evidence_tier == 1 for e in fw.evidence if e.evidence_tier is not None)
                    if not has_tier1:
                        issues.append(BlueprintValidationIssue(
                            section="technology_stack",
                            field=f"frameworks[{fw.name}]",
                            issue_type="inconsistent",
                            severity="warning",
                            message=f"Application framework '{fw.name}' is VERIFIED but lacks Tier 1 (direct structural) evidence",
                        ))

    def _validate_backward_compat(
        self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]
    ) -> None:
        """Validate backward-compat sections are consistent with v3 sections."""

        # project_overview should match repository_overview
        if blueprint.project_overview.project_type != blueprint.repository_overview.type:
            issues.append(BlueprintValidationIssue(
                section="project_overview",
                field="project_type",
                issue_type="inconsistent",
                severity="warning",
                message=f"project_type '{blueprint.project_overview.project_type}' != repository_overview.type '{blueprint.repository_overview.type}'",
            ))

        # architecture_overview should match architecture_analysis
        if blueprint.architecture_overview.primary_pattern != blueprint.architecture_analysis.primary_pattern:
            issues.append(BlueprintValidationIssue(
                section="architecture_overview",
                field="primary_pattern",
                issue_type="inconsistent",
                severity="warning",
                message=f"Architecture pattern mismatch between v2 and v3",
            ))

        # major_modules count should match business_domains
        if len(blueprint.major_modules) > len(blueprint.business_domains) + 2:
            issues.append(BlueprintValidationIssue(
                section="major_modules",
                field="count",
                issue_type="inconsistent",
                severity="info",
                message=f"More major_modules ({len(blueprint.major_modules)}) than business_domains ({len(blueprint.business_domains)})",
            ))

    def _compute_score(
        self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]
    ) -> int:
        """Compute overall validation score 0-100."""
        base_score = blueprint.confidence_report.overall

        # Deduct for issues
        error_count = sum(1 for i in issues if i.severity == "error")
        warning_count = sum(1 for i in issues if i.severity == "warning")
        info_count = sum(1 for i in issues if i.severity == "info")

        score = base_score - (error_count * 15) - (warning_count * 5) - (info_count * 1)
        return max(0, min(100, score))

    def _build_summary(
        self, blueprint: BlueprintFullResponse, issues: List[BlueprintValidationIssue]
    ) -> Dict[str, Any]:
        """Build validation summary."""
        return {
            "total_issues": len(issues),
            "errors": sum(1 for i in issues if i.severity == "error"),
            "warnings": sum(1 for i in issues if i.severity == "warning"),
            "info": sum(1 for i in issues if i.severity == "info"),
            "sections_checked": [
                "repository_overview", "architecture_analysis", "technology_stack",
                "business_domains", "service_architecture", "api_architecture",
                "database_architecture", "core_workflows", "security_considerations",
                "environment_variables", "confidence_report", "evidence_report"
            ],
            "evidence_validation_rate": (
                blueprint.evidence_report.validated_claims / blueprint.evidence_report.total_claims
                if blueprint.evidence_report.total_claims > 0 else 0
            ),
            "overall_confidence": blueprint.confidence_report.overall,
        }

    def _get_section(self, blueprint: BlueprintFullResponse, section_path: str) -> Any:
        """Get a section by dot-notation path."""
        return self._get_nested_section(blueprint, section_path)

    def _get_nested_section(self, blueprint: BlueprintFullResponse, path: str) -> Any:
        """Get nested section by dot-notation path (e.g., 'technology_stack.frameworks')."""
        parts = path.split('.')
        current = blueprint

        for part in parts:
            if current is None:
                return None
            if hasattr(current, part):
                current = getattr(current, part)
            elif isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return None

        return current


def validate_blueprint(
    blueprint: BlueprintFullResponse,
    config: Optional[BlueprintValidationConfig] = None,
) -> BlueprintValidationResult:
    """Convenience function to validate a blueprint."""
    validator = BlueprintValidator(config)
    return validator.validate(blueprint)